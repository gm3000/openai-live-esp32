from apps16 import Spec

SPEC=Spec(credit_on='math_correct',name='ui_stars',label='学习积分',shareable=True,hint='show earned math points; no manual award',
          rows=(0x180,0x180,0x3c0,0x3c0,0x7e0,0xffff,0x7ffe,0x3ffc,0x1ff8,0xff0,0x1ff8,0x1ff8,0x3c3c,0x300c,0,0))


def render(ctx,value,now):
    week=ctx.week()
    return ctx.page(f'今天 {week[-1]} 分',('练一题','ui_math'),('返回','menu'),
                    title=f'近七天 {sum(week)} 分',bars=week)
