from ..audio.service import inspect as inspect_audio, verify, waveform
from ..capture.service import capture_view, insert, markers, name, object_fields, register, registration_view, source_profile, strip
from ..policy.service import by_availability, describe as policy_report, playback_profiles, play_check, schedule_coverage, timeline_report
from ..timing.service import coverage_report, estimate, inspect as inspect_clock, station_to_source
from ..window.service import alignment_for_seconds, assemble, describe as excerpt_report, inspect_extent, preview_levels, request
from .contracts import Conflict, DeskError, Kind
from .store import Ledger


class Desk:
    def __init__(self, path):
        self.ledger = Ledger(path)

    def close(self):
        self.ledger.close()

    def get(self, key):
        return self.ledger.get(key)

    def apply(self, action, data):
        payload = object_fields(data, {'tape'})
        tape = name(payload['tape'], 'tape')
        if action in ('register', 'append', 'draft', 'issue'):
            with self.ledger.transaction():
                return self._write(action, tape, payload)
        return self._read(action, tape, payload)

    def _read(self, action, tape, data):
        if action in ('get', 'play', 'preview', 'waveform'):
            ticket = name(object_fields(data, {'ticket'})['ticket'], 'ticket')
            kind = Kind.DRAFT if action == 'preview' else Kind.ISSUED
            asset = self.get(f'{kind.value}/{tape}/{ticket}')
            verify(asset['wav'], asset['audio'])
            inspect_extent(asset, asset['audio']['rate'], asset['audio']['frame_count'])
            if action == 'play':
                target = object_fields(data, {'target'})['target']
                play_check(asset, target)
            if action == 'waveform':
                fields = object_fields(data, {'frame_start', 'frame_stop', 'bucket_frames'})
                return {'tape': tape, 'ticket': ticket, 'buckets': waveform(
                    asset['wav'], fields['frame_start'], fields['frame_stop'], fields['bucket_frames'])}
            return asset
        current = self.get(f'tape/{tape}')
        marks = markers(current['markers'])
        outcome = estimate(marks)
        if action == 'receipts':
            return {'tape': tape, 'receipts': self.ledger.check_receipts(tape), 'targets': playback_profiles()}
        if action == 'diagnose':
            return inspect_clock(marks, outcome)
        if action == 'catalog':
            profile = source_profile(current['strips'], current['rate'])
            alignment = coverage_report(profile['coverage'], outcome.offset)
            return dict(registration_view(current), source=profile['coverage'],
                        station=alignment['station_intervals'], source_profile=profile, clock_coverage=alignment,
                        drafts=self.ledger.keys('draft', tape), issued=self.ledger.keys('issued', tape))
        if action == 'schedule':
            bounds = object_fields(data, {'window'})['window']
            selected = request(bounds, current['rate'])
            profile = source_profile(current['strips'], current['rate'])
            alignment = coverage_report(profile['coverage'], outcome.offset)
            availability = schedule_coverage(current['restricted'], alignment['station_intervals'], selected.bounds)
            return dict(policy_report(current['restricted'], selected.bounds), coverage=availability,
                        station_alignment=alignment['mapped'])
        if action == 'levels':
            bounds = object_fields(data, {'window'})['window']
            levels = preview_levels(self._strips(current), outcome.offset, bounds, current['rate'])
            levels['source_profile'] = capture_view(current, station_to_source(bounds, outcome.offset))
            return levels
        raise DeskError('unknown desk action')

    @staticmethod
    def _strips(current):
        return tuple(map(strip, current['strips']))

    def _write(self, action, tape, data):
        key = f'tape/{tape}'
        if action == 'register':
            packed = register(data)
            if self.ledger.find(key) is not None:
                raise Conflict('tape already registered')
            self.ledger.save(key, dict(packed, strips=[], revision=0))
            return {'tape': tape, 'capture_revision': 0}
        current = self.get(key)
        if action == 'append':
            changed = insert(current['strips'], object_fields(data, {'strip'})['strip'], current['rate'])
            if changed:
                current['revision'] += 1
                self.ledger.save(key, current)
            return {'strips': len(current['strips']), 'capture_revision': current['revision'], 'changed': changed}
        ticket = name(object_fields(data, {'ticket'})['ticket'], 'ticket')
        draft = f'draft/{tape}/{ticket}'
        issued = f'issued/{tape}/{ticket}'
        previous = self.ledger.find(issued)
        if action == 'issue':
            if previous is not None:
                return previous
            asset = self.get(draft)
            self.ledger.save(issued, asset)
            return asset
        if previous is not None:
            raise Conflict('ticket already issued')
        if self.ledger.find(draft) is not None and not data.get('refresh'):
            raise Conflict('preview already exists')
        requested = object_fields(data, {'window'})['window']
        asset = self._excerpt(tape, ticket, current, requested)
        self.ledger.save(draft, asset)
        return asset

    def _excerpt(self, tape, ticket, current, requested):
        result = estimate(markers(current['markers']))
        asset = assemble(self._strips(current), result.offset, requested, current['rate'], current['restricted'])
        asset.update(tape=tape, ticket=ticket, capture_revision=current['revision'], offset=result.offset,
                     audio=inspect_audio(asset['wav']).describe())
        extent = inspect_extent(asset, current['rate'], asset['audio']['frame_count'])
        availability = by_availability(asset['positions'], asset['holes'])
        positions = alignment_for_seconds(asset, current['rate'])
        ranges = timeline_report(asset)
        asset['station_frame_ranges'] = positions
        asset['written_ranges'] = [list(span) for span in ranges['written_ranges']]
        asset.update(excerpt_report(asset), available=[list(span) for span in availability['available']],
                     hole_spans=[list(span) for span in availability['holes']], extent=extent)
        return asset
