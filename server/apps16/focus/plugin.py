from apps16 import Spec

SPEC=Spec(credit_on='focus_complete',name='ui_focus',label='番茄钟',minutes=25,hint='value 1..99 starts focus minutes; 0 shows history and start button',
          rows=(0,0x60,0x1e0,0x7f8,0x3ffc,0x7ffe,0x73ce,0x67e6,0x67e6,0x73ce,0x7ffe,0x3ffc,0x3ffc,0x1ff8,0x7e0,0))


def render(ctx,value,now):
    if 1<=value<=99:
        s=ctx.screen
        s.focus=True
        return s.timer('start',value*60,now)
    if value:
        return 'error: focus minutes 1..99'
    week=ctx.week()
    m=ctx.config.minutes
    return ctx.page(f'今日 {week[-1]} 次',(f'{m}分',ctx.action(m)),('返回','menu'),bars=week)
