"""Negotiated Alpha 12 device tool. Keep the MCU offer within 4096 bytes."""
DYNAMIC = 'StackChan Alpha 15 ui'
WATCH = 'StackChan Alpha 14 watch'
PROFILE = 'StackChan Alpha 12 stage'
OPS = ['story', 'number', 'quiz', 'choices', 'score', 'progress', 'card', 'face',
       'math', 'answer', 'guess', 'try', 'reset']


def declare(tools):
    for t in tools:
        if t.get('name') != 'capture_photo':
            t.pop('description', None)
    properties = dict(op=dict(type='string', enum=OPS), title=dict(type='string'),
                      text=dict(type='string'), value=dict(type='integer'))
    tools.append(dict(type='function', name='stage', strict=True,
                      parameters=dict(type='object', properties=properties,
                                      required=list(properties), additionalProperties=False)))


def expand(config, watch=False, dynamic=False):
    response = config['delegation']['responses']
    stage = next(t for t in response['tools'] if t.get('name') == 'stage')
    stage['description'] = (
        'Story before narration: title=2-6 comma-separated moods Happy,Curious,Thinking,Surprise,Shy,Sad,Laugh,Calm; '
        'text=none or one permitted gesture sway/cheer/muse/hello; value=4..24 seconds. For 16s+ optional pair e.g. hello,sway at 0/12s. '
        'Screen: title <=11 chars, text <=22. number/score/progress use value (progress 0..100). '
        'quiz/choices/card use title and text. math title e.g. 7+8 or 18-5 (0..99), wait for answer op value, '
        'guess starts hidden 1..100; try value per guess. reset clears session score. face clears screen. Unused fields empty or 0.')
    config['instructions'] = (
        '讲故事前委派stage story，收到排队回执直接讲。别动用none。'
        '显示、猜数字、口算出题与判分、选项、积分、进度、恢复脸均先委派stage，逐题等回答。'
        + config['instructions'])

    if watch:
        # Expand only after checking the compact firmware offer. Do not mutate OPS.
        stage['parameters']['properties']['op']['enum'] = OPS + ['watch_start','watch_stop','watch_status']
        stage['description'] += (
            ' Stopwatch counts UP. stage op watch_start starts or keeps running, watch_stop freezes, '
            'watch_status reads elapsed_ms. Empty title/text and value=0. For countdown durations use countdown.')
        config['instructions'] = (
            '秒表先委派stage：开始计时watch_start，停止watch_stop，'
            '用时watch_status，按elapsed_ms回答。'
            + config['instructions'])

    if dynamic:
        import ui_apps
        stage['parameters']['properties']['op']['enum'] += list(ui_apps.APPS)
        stage['description'] += ' To display apps, call stage op: ' + ', '.join(
            name+'='+label for name,(label,_) in ui_apps.APPS.items()) + '. Display only. Use host_home for writes.'
        config['instructions'] = '显示清单先委派stage。' + config['instructions']
