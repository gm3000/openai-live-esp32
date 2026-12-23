"""Create a trusted, local-only app directory. Never overwrite an existing app."""
import argparse
from pathlib import Path
import re

import apps16


def create(slug,label,root=Path(__file__).parent/'apps16'):
    if not re.fullmatch('[a-z][a-z0-9_]{0,19}',slug):
        raise ValueError('Use an ASCII slug starting with a letter')
    name='ui_'+slug
    apps16.Spec(name=name,label=label,hint='open')
    if not label.isalnum() or any(label==s.label for s,_ in apps16.REGISTRY.values()):
        raise ValueError('Use a unique label of one to four characters')
    if slug in ('watch','timer','math','shopping','todo','water','open','catalog') or label in (
            '秒表','倒计时','口算','购物','待办','喝水'):
        raise ValueError('Reserved name')
    folder=root/slug
    folder.mkdir()
    plugin=folder/'plugin.py'
    plugin.write_text(f"""from apps16 import Spec

SPEC=Spec(name={name!r},label={label!r},hint='value 0 displays the app')


def render(ctx,value,now):
    return ctx.page('准备好了',('返回','menu'),('关闭','face'))
""",encoding='utf8')
    return plugin


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('slug')
    parser.add_argument('label')
    args=parser.parse_args()
    print(create(args.slug,args.label))
