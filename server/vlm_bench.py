"""Offline StackChan VLM comparison. Preparation downloads only public COCO images."""
import argparse
import base64
import hashlib
import json
import math
import statistics
import subprocess
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

TARGETS = {47: ('杯', '马克杯'), 77: ('手机','智能电话','移动电话','智能机'),
           44: ('瓶',), 46: ('酒杯','高脚杯','红酒杯','香槟杯'),
           52: ('香蕉',), 75: ('遥控',)}
COCO_NAMES = {47:'cup',77:'cell phone',44:'bottle',46:'wine glass',52:'banana',75:'remote'}
PROMPT = '灰度照片中央最主要的一个实物是什么？只输出一个简短的中文物品名，不说颜色，不解释，不确定就输出不确定。'
ROOT = Path('samples')


def prepare():
    from PIL import Image, ImageOps
    from concurrent.futures import ThreadPoolExecutor
    meta = json.loads(Path('val.json').read_text())
    validate_categories(meta['categories'])
    ROOT.mkdir(exist_ok=True)

    def fetch(category):
        samples = []
        candidates = [a for a in meta['annotations'] if a['category_id']==category
                      and not a['iscrowd'] and min(a['bbox'][2:]) >= 36]
        candidates.sort(key=lambda a: (-a['area'], a['id']))
        used = set()
        for a in candidates:
            key = a['image_id']
            if key in used:
                continue
            used.add(key)
            src = ROOT / f'{key:012d}.jpg'
            if not src.exists():
                url='https://s3.amazonaws.com/images.cocodataset.org/val2017/'+src.name
                if subprocess.run(['curl','--max-time','15','-fsSL',url,'-o',str(src)]).returncode:
                    continue
            x,y,w,h = a['bbox']
            with Image.open(src) as image:
                image = image.convert('L')
                size = max(w*.75,h)
                # Four-to-three context around one object. Clamp to the photograph.
                box = (max(0,int(x+w/2-size)),max(0,int(y+h/2-.75*size)),
                       min(image.width,math.ceil(x+w/2+size)),min(image.height,math.ceil(y+h/2+.75*size)))
                gray = ImageOps.pad(image.crop(box),(320,240),color=127)
                name = f"{a['id']}.jpg"
                gray.save(ROOT/name,quality=70)
            samples.append(dict(file=name,category=category,image_id=key,
                                sha256=hashlib.sha256((ROOT/name).read_bytes()).hexdigest()))
            if len(samples)==4:
                break
        if len(samples)!=4:
            raise RuntimeError(f'insufficient samples: {category}')
        print(category,len(samples),flush=True)
        return samples

    with ThreadPoolExecutor(max_workers=4) as pool:
        groups = list(pool.map(fetch,TARGETS))
    cases = [s for group in zip(*groups) for s in group]
    validate_cases(cases)
    (ROOT/'cases.json').write_text(json.dumps(cases,indent=2))


def validate_categories(categories):
    names = {x['id']:x['name'] for x in categories}
    if any(names.get(k) != COCO_NAMES[k] for k in TARGETS):
        raise ValueError('COCO category mismatch')


def validate_cases(cases):
    if ([c['category'] for c in cases] != list(TARGETS)*4 or
            any(len({c[key] for c in cases}) != len(cases) for key in ('sha256','image_id'))):
        raise ValueError('Unexpected or duplicate benchmark input')


def api(route, data=None, port=11439):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(f'http://127.0.0.1:{port}/'+route,body,
                                 headers={'Content-Type':'application/json'})
    local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with local.open(req,timeout=120) as res:
        return json.load(res)


def health():
    processes = subprocess.check_output(['ps','-Ao','rss=,comm='],text=True).splitlines()
    return dict(runner_rss_kib=sum(int(line.split()[0]) for line in processes
                                    if line.rstrip().endswith('llama-server')),
                swap=subprocess.check_output(['sysctl','-n','vm.swapusage'],text=True).strip(),
                pressure=subprocess.check_output(['memory_pressure','-Q'],text=True).strip().splitlines()[-1])


def summarize(rows):
    durations=sorted(r['wall_ms'] for r in rows)
    return dict(n=len(rows),hits=sum(r['hit'] for r in rows),
                median_ms=statistics.median(durations),
                p95_ms=durations[math.ceil(len(rows)*.95)-1],max_ms=max(durations),
                classes={str(c):sum(r['hit'] for r in rows if r['category']==c) for c in TARGETS})


@contextmanager
def runner(tag, tokens, *, quiet=False):
    if not tokens:
        try:
            yield
        finally:
            api('api/generate',dict(model='qwen3-vl:'+tag,keep_alive=0,stream=False))
        return
    spec=json.loads(Path('models/manifests/registry.ollama.ai/library/qwen3-vl',tag).read_text())
    files={layer['mediaType'].split('.')[-1]: 'models/blobs/'+layer['digest'].replace(':','-')
           for layer in spec['layers']}
    cmd=['runtime/llama-server','-m',files['model'],'--mmproj',files['projector'],
         '--host','127.0.0.1','--port','11440','--parallel','1','-c','2048',
         '--cache-ram','0','--image-min-tokens','32','--image-max-tokens',str(tokens),
         '--no-webui','--jinja']
    with open('/dev/null' if quiet else f'runner-{tag}-{tokens}.log','w') as log:
        child=subprocess.Popen(cmd,stdout=log,stderr=log)
        try:
            for _ in range(240):
                if child.poll() is not None:
                    raise RuntimeError('Local runner exited')
                try:
                    if api('health',port=11440).get('status')=='ok':
                        break
                except OSError:
                    pass
                time.sleep(.25)
            else:
                raise TimeoutError('Model startup timeout')
            yield
        finally:
            child.terminate()
            child.wait(timeout=15)


def infer(model, raw, tokens, prompt=PROMPT, max_tokens=24):
    image=base64.b64encode(raw).decode()
    if not tokens:
        payload=dict(model=model,prompt=prompt,images=[image],stream=False,keep_alive='3m',
                     options=dict(num_ctx=2048,num_predict=max_tokens,temperature=0))
        return api('api/generate',payload)
    content=[dict(type='image_url',image_url=dict(url='data:image/jpeg;base64,'+image)),
             dict(type='text',text=prompt)]
    data=dict(model='local',messages=[dict(role='user',content=content)],
              temperature=0,max_tokens=max_tokens,stream=False,cache_prompt=False)
    r=api('v1/chat/completions',data,11440)
    choice=r['choices'][0]
    return dict(response=choice['message']['content'] or '',done_reason=choice['finish_reason'],
                prompt_eval_count=r['usage']['prompt_tokens'],eval_count=r['usage']['completion_tokens'])


def bench(tag, tokens):
    cases=json.loads((ROOT/'cases.json').read_text())
    validate_cases(cases)
    model='qwen3-vl:'+tag
    if model not in [m['name'] for m in api('api/tags')['models']]:
        raise RuntimeError('Expected a verified local model')
    if api('api/ps')['models']:
        raise RuntimeError('Expected a clean test server')
    print('Starting',model,flush=True)
    report=dict(model=model,version=api('api/version'),start=health(),rows=[],tokens=tokens)
    began=time.monotonic()
    with runner(tag,tokens):
        for index,case in enumerate([cases[-1]]+cases):
            raw=(ROOT/case['file']).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=case['sha256']:
                raise ValueError('Changed input')
            start=time.monotonic() if index else began
            # Flip the public warmup frame so no timed input repeats its bytes.
            if not index:
                import io
                from PIL import Image, ImageOps
                buf=io.BytesIO()
                ImageOps.mirror(Image.open(io.BytesIO(raw))).save(buf,'JPEG',quality=70)
                raw=buf.getvalue()
            result=infer(model,raw,tokens)
            latency=round(1000*(time.monotonic()-start))
            text=result['response'].strip()
            category=case['category']
            hit=any(w in text for w in TARGETS[category])
            if category==47 and ('高脚' in text or '酒杯' in text):
                hit=False
            row=dict(**case,answer=text,hit=hit,wall_ms=latency,stop=result.get('done_reason'),
                     **{k:result.get(k) for k in ('prompt_eval_count','eval_count','total_duration',
                                                   'load_duration','prompt_eval_duration','eval_duration')})
            if index==0:
                report.update(cold=row,loaded=api('api/ps')['models'],loaded_health=health())
                print('loaded',[(m['size'],m['size_vram']) for m in report['loaded']],flush=True)
            else:
                report['rows'].append(row)
            print(index,category,text[:40],hit,latency,flush=True)
        report.update(summary=summarize(report['rows']),end=health())
        print(report['summary'],report['end'],flush=True)
        Path(f'results-{tag}-{tokens}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['prepare','2b-instruct','4b-instruct'])
    parser.add_argument('--tokens',type=int,choices=[0,96,192],default=0)
    args=parser.parse_args()
    task=args.action
    if task=='prepare':
        prepare()
    else:
        bench(task,args.tokens)
