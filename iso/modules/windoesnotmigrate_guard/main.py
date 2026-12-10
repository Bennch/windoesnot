# SPDX-License-Identifier: GPL-3.0-or-later
"""Stop before partitioning while an in-installer import cannot be protected."""
import json
import importlib.util
from pathlib import Path

try:
    _here = Path(__file__).resolve().parent
except NameError:  # Calamares' embedded Python does not define __file__ for job modules
    _here = Path('/usr/lib/calamares/modules/windoesnotmigrate_guard')
spec = importlib.util.spec_from_file_location("windoesnot_block_identity", _here / "block_identity.py")
block_identity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(block_identity)
import libcalamares


def pretty_name():
    return ('Windows-Datenquelle prüfen' if str(libcalamares.globalstorage.value('locale')).startswith('de')
            else 'Check Windows migration source')


def has_selection(raw):
    """Reject malformed plans instead of accidentally allowing partitioning."""
    plan = json.loads(raw)
    if isinstance(plan, dict) and plan.get('kind') == 'linux':
        if plan.get('schema') != 1 or not isinstance(plan.get('users'), list):
            raise ValueError('Invalid Linux migration plan')
        for user in plan['users']:
            if not isinstance(user, dict) or not isinstance(user.get('selected', True), bool):
                raise ValueError('Invalid Linux migration selection')
        # Package and system selections are not yet represented by this guard.
        # Treat every Linux plan as selected until the complete schema is handled.
        return True
    if not isinstance(plan, dict) or not isinstance(plan.get('profiles'), list):
        raise ValueError('Invalid migration plan')
    selected = False
    for profile in plan['profiles']:
        if not isinstance(profile, dict) or not isinstance(profile.get('items'), list):
            raise ValueError('Invalid migration plan')
        for item in profile['items']:
            if not isinstance(item, dict) or not isinstance(item.get('selected'), bool):
                raise ValueError('Invalid migration plan')
            selected |= item['selected']
    handoff = plan.get('handoff')
    if handoff is not None:
        if not isinstance(handoff, dict) or not isinstance(handoff.get('wlan_selected', False), bool):
            raise ValueError('Invalid migration plan')
        selected |= handoff.get('wlan_selected', False)
        # An envelope can be imported even when no folder or WLAN is selected.
        if not isinstance(handoff.get('chromium_envelope', False), bool):
            raise ValueError('Invalid browser envelope selection')
        selected |= handoff.get('chromium_envelope', False)
    return selected


def run():
    storage = libcalamares.globalstorage
    raw = storage.value('windoesnotMigrateManifest')
    if not raw:
        return None
    invalid = False
    linux = False
    try:
        candidate = json.loads(raw)
        linux = isinstance(candidate, dict) and candidate.get('kind') == 'linux'
        if not has_selection(raw):
            return None
    except (ValueError, TypeError):
        # A plan that cannot be read is never trusted, whatever the install choice is.
        libcalamares.utils.warning('windoesnotmigrate guard: invalid migration plan')
        invalid = True
    # The import reads the Windows partition after partitioning. "Alongside" only shrinks an existing
    # partition and never deletes or formats one, so the source survives. For erase,
    # replace and manual, require proof that every writable disk is separate.
    # A transfer package is a copy on another disk or share; the old system itself is not touched by this
    # installer. Calamares offers no erase action for a disk with mounted partitions, so the mounted package
    # disk cannot be wiped by "erase" either. Package plans therefore work with every install choice.
    if linux and not invalid and isinstance(candidate, dict) and candidate.get('package'):
        return None
    choices = storage.value('partitionChoices') or {}
    if not invalid and isinstance(choices, dict) and choices.get('install') == 'alongside':
        # Same rule for Linux sources: "alongside" only shrinks a partition (its data stays).
        return None
    # Calamares publishes this plan while building the partition job queue, before
    # the guard runs. It includes dirty disks, every mount target and the bootloader
    # target. Missing or unresolved targets never prove a second-disk install safe.
    if not invalid and isinstance(candidate, dict) and isinstance(choices, dict) and choices.get('install') in ('erase', 'replace', 'manual'):
        plan = storage.value('windoesnotPartitionDevicePlan')
        if (isinstance(plan, dict) and plan.get('schema') == 1
                and plan.get('bootTargetKnown') is True
                and isinstance(plan.get('writableTargets'), list)
                and all(isinstance(x, str) and x.startswith('/dev/') for x in plan['writableTargets'])
                and isinstance(candidate.get('device'), str) and candidate['device'].startswith('/dev/')):
            try:
                if block_identity.disjoint_backing(candidate['device'], plan['writableTargets']):
                    return None
            except block_identity.UnknownBlockIdentity as error:
                libcalamares.utils.warning('windoesnotmigrate guard: block identity unknown: ' + str(error))
    if linux:
        if str(storage.value('locale')).startswith('de'):
            return ('Linux-Datenquelle schützen',
                    'Die Linux-Quelle oder die Installationsziele konnten nicht sicher geprüft werden. '
                    'Die Installation wurde vor der Partitionierung angehalten, um die Quelle zu schützen. '
                    'Wähle „Parallel installieren“ oder eine andere, sicher getrennte Zielplatte. Schalte den Datenumzug aus, '
                    'wenn du die Platte stattdessen löschen willst. Nach dem Umzug kann das alte System später entfernt werden.')
        return ('Protect Linux migration source',
                'The Linux source or installation targets could not be verified safely. '
                'Installation stopped before partitioning to protect the source. '
                'Choose "Install alongside" or a verified separate target disk. Switch the data move off '
                'if you want to erase the disk instead. After migration the old system can be removed later.')
    if str(storage.value('locale')).startswith('de'):
        return ('Windows-Datenquelle schützen',
                'Der Datenumzug ist nur möglich, wenn Windows bestehen bleibt: Wähle „Parallel installieren“ oder eine sicher getrennte Zielplatte '
                'oder schalte den Datenumzug aus. Die Installation wurde vor der Partitionierung angehalten, '
                'damit keine Daten verloren gehen. Nach dem Umzug kann das alte System später entfernt werden.')
    return ('Protect Windows migration source',
            'Data migration only works while Windows stays on the disk: choose "Install alongside" or a verified separate target disk, or switch '
            'the migration off. Installation stopped before partitioning so that no data is lost. '
            'After migration the old system can be removed later.')
