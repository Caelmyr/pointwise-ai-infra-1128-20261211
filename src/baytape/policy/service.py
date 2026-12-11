from .availability import clip, contains, outside, overlaps, spans, union
from .contracts import ConsumerLimits, Playback, PlaybackError, ScheduledCoverage, Target


# Stable outbound rule chosen by BayTape for the full-axis receipt.
OUTBOUND_RULE = 'full-axis-receipt-v1'
OUTBOUND_RULE_TEXT = (
    '签发件始终按请求的站点半开窗口 [start,stop) 生成唯一一个 WAV，帧数恒为 '
    '(stop-start)*rate，第 i 帧秒对应站点秒 start+i，可用 station_frame_ranges/timeline 核对。'
    '只有“当时确实收录”且“不在 restricted 站点范围内”的秒会写入真实 PCM；'
    '未收录秒(holes)与站点限制秒(restricted_seconds)在同一时间轴上以零帧占位并分别标记，'
    '受限声音绝不会进入 WAV。真实全零录音在 timeline 中标记为 silence，与 missing/restricted 的零占位可区分。'
    'overlay 接收方拿到完整时间轴文件与区间清单，用于对齐巡检秒表；代价是文件含零占位秒，'
    '必须结合清单判断哪些秒有可听实音。listen 接收方只接受整窗全部为已收录且允许外发的连续实音，'
    '窗口中间存在缺秒或限秒时拒绝签发播放，绝不把两段拼成假连续；值班员应按各自可交接秒窗分别建票。'
    '正常完整、无限制的秒窗对两个入口返回同一件。')


def blocked_seconds(source):
    """Restricted station seconds carried by an asset (older assets default to none)."""
    blocked = source.get('restricted_seconds') or []
    if not isinstance(blocked, list) or any(type(value) is not int for value in blocked):
        raise PlaybackError('invalid timeline restricted seconds')
    return blocked


def deliverable_ranges(source):
    """Contiguous station spans that carry captured AND allowed sound."""
    positions = source['positions']
    unavailable = set(source['holes']) | set(blocked_seconds(source))
    return spans(second for second in positions if second not in unavailable)


def play_check(source, target):
    try:
        destination = Target(target)
    except ValueError as error:
        raise PlaybackError('unknown playback target') from error
    positions = source['positions']
    requested = source['requested']
    ranges = stored_timeline(positions, source["holes"], requested)
    if not positions:
        raise PlaybackError('consumer requires a nonempty clip')
    blocked = blocked_seconds(source)
    if destination == Target.LISTEN and (source['holes'] or blocked or len(ranges) != 1):
        runs = [list(span) for span in deliverable_ranges(source)]
        guidance = ''
        if runs:
            windows = ', '.join(f'[{start},{stop})' for start, stop in runs)
            guidance = f'；可交接的连续秒窗为 {windows}，请按这些秒窗分别建票，服务不会拼接两段'
        raise PlaybackError(
            'continuous listener requires real audio throughout the clip; '
            'the requested axis contains missing or station-restricted seconds' + guidance)
    if destination == Target.OVERLAY and ranges != [tuple(requested)]:
        raise PlaybackError('overlay requires the complete station timeline')
    return Playback(destination, positions[0], len(positions))


def delivery_plan(source):
    """Describe the actual file each playback entry would hand out."""
    positions = source['positions']
    requested = list(source['requested'])
    rate = source.get('audio', {}).get('rate')
    axis_ranges = [list(span) for span in spans(positions)]
    deliverable = [list(span) for span in deliverable_ranges(source)]
    restricted = [list(span) for span in spans(sorted(set(blocked_seconds(source)) & set(positions)))]
    missing = [list(span) for span in spans(sorted(source['holes']))]
    listen_ready = bool(positions) and not source['holes'] and not blocked_seconds(source) and len(axis_ranges) == 1
    return {
        'rule': OUTBOUND_RULE,
        'rule_text': OUTBOUND_RULE_TEXT,
        'requested': requested,
        'wav': {
            'frame_count': source.get('audio', {}).get('frame_count'),
            'rate': rate,
            'axis_ranges': axis_ranges,
        },
        'deliverable_ranges': deliverable,
        'restricted_ranges': restricted,
        'missing_ranges': missing,
        'overlay': {
            'accepted': axis_ranges == [requested] and bool(positions),
            'file': 'issued-wav-full-axis',
            'ranges': axis_ranges,
            'note': '完整请求时间轴；零占位秒的原因见 missing_ranges/restricted_ranges/timeline',
        },
        'listen': {
            'accepted': listen_ready,
            'file': 'issued-wav' if listen_ready else None,
            'ranges': deliverable if listen_ready else [],
            'reason': None if listen_ready else
                      '窗口内存在未收录或站点限制秒，listen 不接受拼接后的假连续；请按 deliverable_ranges 分别建票',
            'alternative_windows': [] if listen_ready else deliverable,
        },
    }


def describe(intervals, bounds):
    schedule = union(intervals)
    return {'restricted': clip(schedule, bounds), 'open': outside(schedule, bounds)}


def by_availability(positions, holes):
    missing = set(holes)
    if not missing.issubset(positions):
        raise ValueError('unknown hole position')
    return {'available': spans(second for second in positions if second not in missing),
            'holes': spans(second for second in positions if second in missing)}


__all__ = ['play_check', 'delivery_plan', 'describe', 'by_availability', 'union', 'contains',
           'deliverable_ranges', 'OUTBOUND_RULE', 'OUTBOUND_RULE_TEXT']


def schedule_coverage(intervals, available, bounds):
    """Report the overlap of schedule and intake as an operator-only aggregate."""
    restricted = tuple(clip(union(intervals), bounds))
    capture = tuple(clip(union(available), bounds))
    intersection = tuple(overlaps(restricted, capture))
    return ScheduledCoverage(capture, restricted, intersection).describe()


def stored_timeline(positions, holes, requested):
    if not isinstance(positions, list) or any(type(value) is not int for value in positions):
        raise PlaybackError('invalid timeline positions')
    if not isinstance(holes, list) or any(type(value) is not int for value in holes):
        raise PlaybackError('invalid timeline holes')
    if any(second < requested[0] or second >= requested[1] for second in positions):
        raise PlaybackError('timeline positions outside the requested clock window')
    if len(set(holes)) != len(holes) or not set(holes).issubset(positions):
        raise PlaybackError('timeline hole missing from positions')
    return spans(positions)


def timeline_report(source):
    positions = source['positions']
    holes = source['holes']
    total = stored_timeline(positions, holes, source['requested'])
    absent = spans(sorted(holes))
    return {
        'capture_ranges': outside(absent, total[0]) if len(total) == 1 else [
            present for bounds in total for present in outside(absent, bounds)
        ],
        'gaps': absent,
        'written_ranges': total,
    }


def playback_profiles():
    return {
        Target.OVERLAY.value: ConsumerLimits(True, False).describe(),
        Target.LISTEN.value: ConsumerLimits(False, True).describe(),
    }
