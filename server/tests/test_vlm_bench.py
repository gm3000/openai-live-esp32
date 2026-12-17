"""No server, cameras, or model weights are required for these checks."""
import base64

import vlm_bench as bench


def test_same_image_and_prompt_for_both_runners(monkeypatch):
    calls = []
    def fake(route, data, port=11439):
        calls.append((route,data,port))
        if route == 'api/generate':
            return {'response':'杯子'}
        return {'choices':[{'message':{'content':'杯子'},'finish_reason':'stop'}],
                'usage':{'prompt_tokens':141,'completion_tokens':2}}
    monkeypatch.setattr(bench,'api',fake)
    for budget in (0,96):
        assert bench.infer('qwen3-vl:2b-instruct',b'pixels',budget)['response']=='杯子'
    (_,native,p1),(_,tuned,p2)=calls
    assert (p1,p2)==(11439,11440)
    img, prompt = tuned['messages'][0]['content']
    assert prompt['text']==native['prompt']
    assert img['image_url']['url'].split(',')[1]==native['images'][0]==base64.b64encode(b'pixels').decode()
    assert native['options']['num_predict']==tuned['max_tokens']
    assert native['options']['temperature']==tuned['temperature']==0


def test_nearest_rank_and_macro_counts():
    rows = [dict(category=category,hit=i<3,wall_ms=1+i*6+j)
            for i in range(4) for j,category in enumerate(bench.TARGETS)]
    result = bench.summarize(rows)
    assert result['median_ms']==12.5
    assert result['p95_ms']==23 and result['max_ms']==24
    assert result['hits']==18 and result['n']==24
    assert set(result['classes'].values())=={3}


def test_reject_wrong_category_and_duplicate_inputs():
    import pytest
    rows = [dict(category=c,image_id=i,sha256=str(i)) for i,c in enumerate(list(bench.TARGETS)*4)]
    bench.validate_cases(rows)
    labels = [dict(id=k,name=v) for k,v in bench.COCO_NAMES.items()]
    bench.validate_categories(labels)
    with pytest.raises(ValueError):
        bench.validate_categories([*labels,dict(id=75,name='bed')])
    with pytest.raises(ValueError):
        bench.validate_cases([dict(r,category=65 if r['category']==75 else r['category']) for r in rows])
    with pytest.raises(ValueError):
        bench.validate_cases(rows[:-1]+[rows[5]])


def test_bilingual_review_separates_containers_and_rejects_lists():
    from vlm_review import category_of
    assert category_of('iPhone') == 77
    assert category_of('Wii Remote') == 75
    assert category_of('The main object is a glass of red wine.') == 46
    assert category_of('玻璃杯') == 47
    assert category_of('酒杯') == 46
    assert category_of('玻璃杯、酒杯、木桌') is None
    assert category_of('啤酒') is None
    assert category_of('Pepsi') is None
    assert category_of('bottle or mug') is None
