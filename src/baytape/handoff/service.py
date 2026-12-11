from ..audio.service import inspect as inspect_audio, verify, waveform
from ..capture.service import capture_view, insert, markers, name, object_fields, register, registration_view, source_profile, strip
from ..policy.service import (OUTBOUND_RULE, by_availability, delivery_plan, describe as policy_report,
                              playback_profiles, play_check, schedule_coverage, timeline_report)
from ..timing.service import (coverage_report, diagnose as diagnose_clock, estimate, resolve,
                              require_unique, station_to_source)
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
        resolution = resolve(marks)
        if action == 'receipts':
            return {'tape': tape, 'receipts': self.ledger.check_receipts(tape),
                    'targets': playback_profiles(), 'outbound_rule': OUTBOUND_RULE}
        if action == 'diagnose':
            return diagnose_clock(marks)
        if action == 'catalog':
            profile = source_profile(current['strips'], current['rate'])
            alignment = coverage_report(profile['coverage'], outcome.offset)
            return dict(registration_view(current), source=profile['coverage'],
                        station=alignment['station_intervals'], source_profile=profile, clock_coverage=alignment,
                        clock=resolution.describe(),
                        drafts=self.ledger.keys('draft', tape), issued=self.ledger.keys('issued', tape))
        if action == 'schedule':
            bounds = object_fields(data, {'window'})['window']
            selected = request(bounds, current['rate'])
            profile = source_profile(current['strips'], current['rate'])
            alignment = coverage_report(profile['coverage'], outcome.offset)
            availability = schedule_coverage(current['restricted'], alignment['station_intervals'], selected.bounds)
            return dict(policy_report(current['restricted'], selected.bounds), coverage=availability,
                        station_alignment=alignment['mapped'], clock=resolution.describe())
        if action == 'levels':
            bounds = object_fields(data, {'window'})['window']
            solution = require_unique(marks)
            levels = preview_levels(self._strips(current), solution.offset, bounds, current['rate'],
                                   current['restricted'])
            levels['source_profile'] = capture_view(current, station_to_source(bounds, solution.offset))
            levels['clock'] = resolution.describe()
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
                # Signed receipts are immutable: a repeated issue returns the original artifact.
                return previous
            draft_asset = self.get(draft)
            # First signing compiles the ticket's requested window from the CURRENT ledger.
            # A strip supplemented after the preview therefore reaches the first receipt
            # (visible in capture_revision and the WAV itself), while the stored draft —
            # the operator's original preview — is left untouched and stays readable.
            asset = self._excerpt(tape, ticket, current, draft_asset['requested'])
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
        marks = markers(current['markers'])
        solution = require_unique(marks)
        offset = solution.offset
        asset = assemble(self._strips(current), offset, requested, current['rate'], current['restricted'])
        asset.update(tape=tape, ticket=ticket, capture_revision=current['revision'], offset=offset,
                     clock_status=solution.status,
                     audio=inspect_audio(asset['wav']).describe())
        extent = inspect_extent(asset, current['rate'], asset['audio']['frame_count'])
        availability = by_availability(asset['positions'], asset['holes'])
        positions = alignment_for_seconds(asset, current['rate'])
        ranges = timeline_report(asset)
        restricted_spans = [list(span) for span in policy_report(current['restricted'], asset['requested'])['restricted']]
        deliverable = [list(span) for span in delivery_plan(asset)['deliverable_ranges']]
        asset['station_frame_ranges'] = positions
        asset['written_ranges'] = [list(span) for span in ranges['written_ranges']]
        asset.update(excerpt_report(asset), available=[list(span) for span in availability['available']],
                     hole_spans=[list(span) for span in availability['holes']],
                     restricted_spans=restricted_spans, deliverable_ranges=deliverable, extent=extent)
        asset['delivery'] = delivery_plan(asset)
        return asset
