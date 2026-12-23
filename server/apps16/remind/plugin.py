from apps16 import Spec

SPEC=Spec(name='ui_remind',label='提醒',minutes=10,hint='silent break reminder: 1..99 minutes, 0 status, -1 cancel',
          rows=(0x180,0x3c0,0x7e0,0xff0,0xff0,0x1ff8,0x1ff8,0x1ff8,0x1ff8,0x3ffc,0x7ffe,0,0x3c0,0x180,0,0))


def render(ctx,value,now):
    if not -1<=value<=99:
        return 'error: reminder minutes 1..99'
    due=ctx.alarm(value)
    m=ctx.config.minutes
    return ctx.page(due or '暂无提醒',('取消' if due else f'{m}分',ctx.action(-1 if due else m)),
                    ('返回','menu'),title='休息提醒',ttl=5000 if value else 30000)
