from apps16 import Spec

SPEC=Spec(name='ui_habit',label='打卡',shareable=True,hint='today habit: 0 status, 1 check in, -1 undo only on explicit request',
          rows=(0,0,0,6,14,28,56,0x6070,0x70e0,0x39c0,0x1f80,0xf00,0x600,0,0,0))


def render(ctx,value,now):
    if value not in (-1,0,1):
        return 'error: invalid habit action'
    if value==1 and not ctx.week()[-1]:
        ctx.add(1)
    elif value==-1:
        ctx.add(-1)
    week=ctx.week()
    done=week[-1]>0
    return ctx.page('已打卡' if done else '未打卡', ('撤销' if done else '打卡',ctx.action(-1 if done else 1)),
                    ('返回','menu'),title=f'近七天 {sum(week)} 天',bars=week)
