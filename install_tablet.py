#!/usr/bin/env python3
"""Install the AviTablet 5:3 into an X-Plane 12 aircraft.

Adapted from the generic tablet package's install_tablet.py.

1. Copies the tablet's textures and xlua script into the aircraft folder, and
   writes the two tablet OBJs there, placed at --position (see below). Copies
   AviTab.json (Avitab's settings for this aircraft, e.g. its avionics device)
   into the aircraft folder. The tablet is meant for aircraft without their
   own Avitab integration, so an existing AviTab.json is overwritten.
2. Adds the two tablet objects to the aircraft's .acf file, with the same
   position and rotation offsets as the aircraft's cockpit object, not
   "Clickable" (_obj_flags 9).
3. Merges the tablet's click areas into the aircraft's cockpit OBJ, at the
   same position (see merge_tablet_manipulators.py for why).

Position: the tablet OBJs are centred on their origin. --position X Y Z gives
the tablet centre in metres, in the cockpit OBJ's coordinates (X right, Y up,
Z aft). The installed OBJs and the merged click areas are wrapped in the same
ANIM_trans, so they stay together. Example: the Laminar Cessna 172 SP uses
--position 0 0.375 0.5963 (screen centre at y 0.375 m, z 0.6 m).

The cockpit object is the .acf object entry whose _obj_flags has bit 2048 set
(Plane Maker's cockpit object setting); its file name does not matter.

The .acf and the cockpit OBJ are backed up first (*.pre_avitablet). Running
the script again is safe: steps that are already done are skipped. To move the
tablet, restore the cockpit OBJ backup first and run it again with the new
position. Run it again after an X-Plane update, because updates can replace
the cockpit OBJ.

--uninstall undoes the installation: it puts the *.pre_avitablet backups back
in place of the .acf and the cockpit OBJ, deletes AviTab.json and the whole
objects/avitablet and plugins/xlua/scripts/avitablet folders, including any
files you added to them. Then it deletes plugins/xlua/scripts, plugins/xlua
and plugins, one after the other, as long as each is empty. Changes made to
the .acf or the cockpit OBJ after the installation are lost.

usage (--acf can be left out if the folder has only one .acf file):
    python3 install_tablet.py "<X-Plane 12>/Aircraft/Laminar Research/Cessna 172 SP" --acf Cessna_172SP.acf --position 0 0.375 0.5963
    python3 install_tablet.py <aircraft folder> [--acf FILE] --position X Y Z --dry-run
    python3 install_tablet.py <aircraft folder> [--acf FILE] --identify-cockpit
    python3 install_tablet.py <aircraft folder> [--acf FILE] --uninstall [--dry-run]
"""
import argparse
import re
import shutil
import sys
from pathlib import Path

from merge_tablet_manipulators import (MARK_BEGIN, TABLET_OBJS, MergeError, merge, place)

PACKAGE_DIR = Path(__file__).resolve().parent
BACKUP_SUFFIX = '.pre_avitablet'
COCKPIT_OBJECT = 2048           # flag of the aircraft's cockpit object
NOT_CLICKABLE = '9'             # _obj_flags of the tablet objects
# position (ft) and rotation (deg) offsets, copied from the cockpit object
OFFSET_KEYS = (
    '_v10_att_x_acf_prt_ref', '_v10_att_y_acf_prt_ref', '_v10_att_z_acf_prt_ref',
    '_v10_att_phi_ref', '_v10_att_psi_ref', '_v10_att_the_ref',
)

# Plane Maker object entries, as Plane Maker writes them, added at the next
# free object indices. The offsets (OFFSET_KEYS) are replaced by the cockpit
# object's. Neither object is "Clickable": the tablet's click areas are merged
# into the cockpit object, which is always clickable. A Clickable tablet object
# would make X-Plane ignore the aircraft's VR config.
OBJECTS = [
    {
        '_obj_flags': NOT_CLICKABLE,
        '_v10_att_body': '-1',
        '_v10_att_file_stl': 'avitablet/' + TABLET_OBJS[0],
        '_v10_att_gear': '-1',
        '_v10_att_phi_ref': '0.000000000',
        '_v10_att_psi_ref': '0.000000000',
        '_v10_att_the_ref': '0.000000000',
        '_v10_att_wing': '-1',
        '_v10_att_x_acf_prt_ref': '0.000000000',
        '_v10_att_y_acf_prt_ref': '0.000000000',
        '_v10_att_z_acf_prt_ref': '0.000000000',
        '_v10_is_internal': '32765',
        '_v10_steers_with_gear': '0',
    },
    {
        '_obj_flags': NOT_CLICKABLE,
        '_v10_att_body': '-1',
        '_v10_att_file_stl': 'avitablet/' + TABLET_OBJS[1],
        '_v10_att_gear': '-1',
        '_v10_att_phi_ref': '0.000000000',
        '_v10_att_psi_ref': '0.000000000',
        '_v10_att_the_ref': '0.000000000',
        '_v10_att_wing': '-1',
        '_v10_att_x_acf_prt_ref': '0.000000000',
        '_v10_att_y_acf_prt_ref': '0.000000000',
        '_v10_att_z_acf_prt_ref': '0.000000000',
        '_v10_is_internal': '0',
        '_v10_steers_with_gear': '0',
    },
]

# installed folders (relative to the aircraft)
OBJ_DIR = Path('objects/avitablet')
XLUA_SCRIPT_DIR = Path('plugins/xlua/scripts/avitablet')
INSTALL_DIRS = [OBJ_DIR, XLUA_SCRIPT_DIR]
# package files: textures go to OBJ_DIR as they are, the xlua script folder too
TEXTURES = ('avitablet.png', 'avitablet_NRM.png',
            'avitablet_screen.png', 'avitablet_screen_NRM.png')
XLUA_SRC = Path('xlua/avitablet')
JSON = ('AviTab.json',)        # Avitab's aircraft config, copied to the aircraft folder

COUNT_RE = re.compile(r'^P _obja/count (\d+)\s*$')
OBJ_RE = re.compile(r'^P _obja/(\d+)/(\w+) (.*)$')


def fail(msg):
    sys.exit('error: ' + msg)


def find_acf(aircraft, name):
    if name:
        acf = aircraft / name
        if not acf.is_file():
            fail('%s not found' % acf)
        return acf
    acfs = sorted(aircraft.glob('*.acf'))
    if len(acfs) == 1:
        return acfs[0]
    if not acfs:
        fail('no .acf file in %s' % aircraft)
    fail('several .acf files in %s, choose one with --acf: %s'
         % (aircraft, ', '.join(a.name for a in acfs)))


class Acf:
    """The .acf as text lines, with access to its object entries."""

    def __init__(self, path):
        self.path = path
        # .acf files are plain text; latin-1 round-trips any byte unchanged
        text = path.read_bytes().decode('latin-1')
        self.newline = '\r\n' if '\r\n' in text else '\n'
        self.lines = text.split(self.newline)
        self.changed = False

    def objects(self):
        """{index: {key: (line number, value)}}"""
        objs = {}
        for i, l in enumerate(self.lines):
            m = OBJ_RE.match(l)
            if m and m.group(2) != 'count':
                objs.setdefault(int(m.group(1)), {})[m.group(2)] = (i, m.group(3).strip())
        return objs

    def find(self, file_stl):
        return [n for n, o in self.objects().items()
                if o.get('_v10_att_file_stl', (0, ''))[1].replace('\\', '/') == file_stl]

    def add_tablet(self, offsets):
        """Add the tablet objects with the given offsets ({key: value string})."""
        present = [o['_v10_att_file_stl'] for o in OBJECTS if self.find(o['_v10_att_file_stl'])]
        if len(present) == len(OBJECTS):
            print('%s: tablet objects already present' % self.path.name)
            return
        if present:
            fail('%s contains only part of the tablet (%s). Remove it in Plane Maker '
                 'or restore the backup, then run again.' % (self.path.name, ', '.join(present)))
        count_idx = [i for i, l in enumerate(self.lines) if COUNT_RE.match(l)]
        if len(count_idx) != 1:
            fail('%s: expected exactly one "P _obja/count" line, found %d'
                 % (self.path.name, len(count_idx)))
        ci = count_idx[0]
        count = int(COUNT_RE.match(self.lines[ci]).group(1))
        used = self.objects()
        new = []
        for n, obj in enumerate(OBJECTS, start=count):
            if n in used:
                fail('%s: object index %d is already used although count is %d'
                     % (self.path.name, n, count))
            new += ['P _obja/%d/%s %s' % (n, k, offsets.get(k, v)) for k, v in obj.items()]
        self.lines[ci:ci + 1] = new + ['P _obja/count %d' % (count + len(OBJECTS))]
        self.changed = True
        print('%s: adding tablet objects %d-%d' % (self.path.name, count, count + len(OBJECTS) - 1))

    def align(self, offsets):
        """Existing tablet objects (e.g. installed by hand): give them the cockpit
        object's offsets and make them not Clickable."""
        wanted = dict(offsets, _obj_flags=NOT_CLICKABLE)
        for obj in OBJECTS:
            for n in self.find(obj['_v10_att_file_stl']):
                entry = self.objects()[n]
                for k, value in wanted.items():
                    if k not in entry:
                        fail('%s: object %d has no %s entry' % (self.path.name, n, k))
                    i, old = entry[k]
                    if float(old) != float(value):
                        self.lines[i] = 'P _obja/%d/%s %s' % (n, k, value)
                        self.changed = True
                        print('%s: object %d %s %s -> %s'
                              % (self.path.name, n, k, old, value))

    def cockpit(self, aircraft):
        """Return the cockpit object's OBJ path and its offsets ({key: value string}).

        The cockpit object is the entry with bit 2048 in _obj_flags, whatever its name.
        """
        cockpits = [o for o in self.objects().values()
                    if int(o.get('_obj_flags', (0, '0'))[1]) & COCKPIT_OBJECT]
        if len(cockpits) != 1:
            fail('%s: expected one cockpit object, found %d' % (self.path.name, len(cockpits)))
        entry = cockpits[0]
        stl = entry['_v10_att_file_stl'][1].replace('\\', '/')
        # object paths are relative to the aircraft's objects folder
        path = (aircraft / 'objects' / stl).resolve()
        if not path.is_file():
            fail('cockpit object %s not found' % path)
        missing = [k for k in OFFSET_KEYS if k not in entry]
        if missing:
            fail('%s: cockpit object has no %s entry' % (self.path.name, ', '.join(missing)))
        offsets = {k: entry[k][1] for k in OFFSET_KEYS}
        return path, offsets

    def save(self, dry_run):
        if not self.changed or dry_run:
            return
        backup = self.path.with_name(self.path.name + BACKUP_SUFFIX)
        if not backup.exists():
            shutil.copy2(self.path, backup)
            print('  backup: %s' % backup.name)
        self.path.write_bytes(self.newline.join(self.lines).encode('latin-1'))


def package_files():
    objs = [PACKAGE_DIR / n for n in TABLET_OBJS]
    textures = [PACKAGE_DIR / n for n in TEXTURES]
    json = [PACKAGE_DIR / n for n in JSON]
    missing = [p for p in objs + textures + json if not p.is_file()]
    if not (PACKAGE_DIR / XLUA_SRC).is_dir():
        missing.append(PACKAGE_DIR / XLUA_SRC)
    if missing:
        fail('package incomplete, missing %s' % ', '.join(map(str, missing)))
    return objs, textures, json


def copy_files(aircraft, pos, dry_run):
    objs, textures, json = package_files()
    for src in objs:
        place(src, aircraft / OBJ_DIR / src.name, pos, dry_run)
    for src in textures:
        print('copy %s -> %s' % (src.name, aircraft / OBJ_DIR))
        if not dry_run:
            (aircraft / OBJ_DIR).mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, aircraft / OBJ_DIR / src.name)
    for src in json:
        print('copy %s -> %s' % (src.name, aircraft))
        if not dry_run:
            shutil.copy2(src, aircraft / src.name)
    print('copy %s -> %s' % (XLUA_SRC, aircraft / XLUA_SCRIPT_DIR))
    if not dry_run:
        shutil.copytree(PACKAGE_DIR / XLUA_SRC, aircraft / XLUA_SCRIPT_DIR, dirs_exist_ok=True)


def uninstall_json(aircraft, dry_run):
    """Delete the installed Avitab config."""
    for name in JSON:
        if (aircraft / name).is_file():
            print('delete %s' % name)
            if not dry_run:
                (aircraft / name).unlink()


def uninstall(aircraft, acf, cockpit, dry_run):
    """Restore the installation's backups and delete the installed files."""
    def acf_has_tablet(path):
        a = Acf(path)
        return any(a.find(o['_v10_att_file_stl']) for o in OBJECTS)

    def cockpit_has_tablet(path):
        return any(l.strip().startswith(MARK_BEGIN)
                   for l in path.read_bytes().decode('latin-1').splitlines())

    # check everything first, so that nothing is changed if something is wrong
    restore = []
    for path, has_tablet in ((acf.path, acf_has_tablet), (cockpit, cockpit_has_tablet)):
        backup = path.with_name(path.name + BACKUP_SUFFIX)
        if backup.is_file():
            if has_tablet(backup):
                fail('%s contains the tablet, so it is not a backup from before the '
                     'installation' % backup.name)
            restore.append((backup, path))
        elif has_tablet(path):
            fail('%s contains the tablet, but its backup %s is missing'
                 % (path.name, backup.name))
    for backup, path in restore:
        print('restore %s -> %s' % (backup.name, path.name))
        if not dry_run:
            backup.replace(path)
    uninstall_json(aircraft, dry_run)
    remove_files(aircraft, dry_run)
    print('dry run, nothing changed' if dry_run else
          'done - restart X-Plane or use "Reload aircraft and art"')


def remove_files(aircraft, dry_run):
    """Delete the installed folders, then the xlua folders above the script if empty."""
    removed = set()
    for rel in INSTALL_DIRS:
        dst = aircraft / rel
        if not dst.is_dir():
            continue
        n = sum(1 for f in dst.rglob('*') if f.is_file())
        print('delete folder %s (%d file%s)' % (rel, n, '' if n == 1 else 's'))
        if not dry_run:
            shutil.rmtree(dst)
        removed.add(dst)
    # plugins/xlua/scripts, then plugins/xlua, then plugins; stop at the first one not empty
    for rel in list(XLUA_SCRIPT_DIR.parents)[:-1]:
        d = aircraft / rel
        if not d.is_dir() or any(e not in removed for e in d.iterdir()):
            break
        print('delete empty folder %s' % rel)
        if not dry_run:
            d.rmdir()
        removed.add(d)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('aircraft', type=Path, help='the aircraft folder')
    ap.add_argument('--acf', help='the .acf file in that folder (needed if it has several)')
    ap.add_argument('--position', type=float, nargs=3, metavar=('X', 'Y', 'Z'),
                    help='tablet centre in metres, in the cockpit OBJ\'s coordinates '
                         '(needed to install)')
    ap.add_argument('--dry-run', action='store_true', help='only show what would be done')
    ap.add_argument('--identify-cockpit', action='store_true',
                    help='only print the cockpit object and its offsets, then exit')
    ap.add_argument('--uninstall', action='store_true',
                    help='restore the backups made by the installation and delete the installed files')
    args = ap.parse_args()

    aircraft = args.aircraft.expanduser().resolve()
    if not aircraft.is_dir():
        fail('%s is not a folder' % aircraft)
    acf = Acf(find_acf(aircraft, args.acf))
    cockpit, offsets = acf.cockpit(aircraft)
    print('cockpit object: %s, offsets x %s y %s z %s ft, phi %s psi %s the %s deg'
          % ((cockpit.name,) + tuple(offsets[k] for k in OFFSET_KEYS)))
    if args.identify_cockpit:
        print('  file: %s' % cockpit)
        return
    if args.uninstall:
        uninstall(aircraft, acf, cockpit, args.dry_run)
        return
    if args.position is None:
        fail('--position X Y Z is needed to install (tablet centre in metres, in the '
             'cockpit OBJ\'s coordinates; Cessna 172 SP: 0 0.375 0.5963)')
    if not (aircraft / 'plugins' / 'xlua').is_dir():
        fail('%s has no plugins/xlua folder; the tablet needs xlua' % aircraft)

    objs = package_files()[0]
    try:
        # check first, so that the OBJs and the click areas never end up at
        # different positions
        merge(cockpit, objs, args.position, dry_run=True, log=lambda *a: None)
    except MergeError as e:
        fail(str(e))
    copy_files(aircraft, args.position, args.dry_run)
    acf.add_tablet(offsets)
    acf.align(offsets)
    try:
        merge(cockpit, objs, args.position, args.dry_run)
    except MergeError as e:
        fail(str(e))
    acf.save(args.dry_run)
    print('dry run, nothing changed' if args.dry_run else
          'done - restart X-Plane or use "Reload aircraft and art"')


if __name__ == '__main__':
    main()
