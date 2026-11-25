#!/usr/bin/env python3
"""Merge the AviTablet's click areas into the aircraft's cockpit OBJ.

Adapted from the generic tablet package's merge_tablet_manipulators.py.
install_tablet.py runs this automatically; run it on its own only if you
installed the tablet by hand with Plane Maker.

Why: a separate object with manipulators only reacts to clicks when it is
marked "Clickable" in Plane Maker, and that makes X-Plane ignore the
aircraft's VR config for the cockpit object's manipulators (W/VRCONFIG
warnings in Log.txt). The cockpit object is always clickable, so the
tablet's click areas are appended to it instead. The tablet objects
themselves must then NOT be Clickable.

Differences from the generic tablet:
  - The click areas are not in a separate OBJ but in both tablet OBJs
    (avitablet.obj: power button and tilt/turn handles,
    avitablet_screen.obj: the AviTab screen). Only their parts with a
    manipulator are used: every TRIS outside an ATTR_manip_* is dropped.
  - The tablet OBJs are centred on their origin, so everything is placed
    with one ANIM_trans to the tablet position (metres, in the cockpit OBJ's
    coordinates). install_tablet.py wraps the visible OBJs the same way.

What is appended (all invisible, ATTR_draw_disable):
  - every vertex and index of both tablet OBJs
  - their command sections (animations and ATTR_manip_*), inside
    ANIM_begin / ANIM_trans <position> ... ANIM_end, with TRIS offsets
    shifted, TRIS without a manipulator and ATTR_draw_enable dropped. The
    copy of the screen keeps ATTR_manip_device *and* ATTR_cockpit_device:
    with ATTR_manip_device alone, clicks did not reach the device.

ATTR_manip_drag_rotate (the rotate spot): X-Plane reads its centre and axis
in absolute object coordinates, not in those of the animation it sits in
(Laminar's own cockpit OBJs do the same). XPlane2Blender writes the centre
that way but the axis local, and neither knows about --position. So both
are recomputed from the transforms around the manipulator, evaluated with
all datarefs at 0 (the tablet's rest pose), including the ANIM_trans to
the position.

The cockpit OBJ is backed up first (<name>.pre_avitablet). Running the script
again does nothing if the tablet is already merged at the same position; at
a different position it stops (restore the backup first).

usage: python3 merge_tablet_manipulators.py <aircraft folder> --cockpit-obj FILE
                                            --position X Y Z [--dry-run]

FILE is the aircraft's cockpit object, relative to the aircraft folder. The
cockpit object is the .acf object entry with bit 2048 in _obj_flags;
install_tablet.py <aircraft folder> --identify-cockpit prints it.
X Y Z is the tablet centre in metres, in the cockpit OBJ's coordinates.
"""
import argparse
import math
import shutil
import sys
from pathlib import Path

TABLET_DIR = Path('objects/avitablet')
TABLET_OBJS = ('avitablet.obj', 'avitablet_screen.obj')
BACKUP_SUFFIX = '.pre_avitablet'
MARK_BEGIN = '# avitablet manipulators BEGIN'
MARK_END = '# avitablet manipulators END'
DROP = ('ATTR_draw_enable',)


class MergeError(Exception):
    pass


def read_obj(path):
    text = path.read_bytes().decode('latin-1')
    newline = '\r\n' if '\r\n' in text else '\n'
    return text.split(newline), newline


def parse(lines, name):
    """Return the POINT_COUNTS line index, the counts, and the VT and IDX line indices."""
    pc = [i for i, l in enumerate(lines) if l.split()[:1] == ['POINT_COUNTS']]
    if len(pc) != 1:
        raise MergeError('%s: expected one POINT_COUNTS line' % name)
    counts = [int(x) for x in lines[pc[0]].split()[1:5]]
    if counts[1] or counts[2]:
        raise MergeError('%s: OBJs with VLINE/LIGHT data are not supported' % name)
    kind = [(l.split()[:1] or [''])[0] for l in lines]
    vt = [i for i, k in enumerate(kind) if k == 'VT']
    idx = [i for i, k in enumerate(kind) if k in ('IDX', 'IDX10')]
    if len(vt) != counts[0]:
        raise MergeError('%s: %d VT lines, but POINT_COUNTS says %d' % (name, len(vt), counts[0]))
    n_idx = sum(len(lines[i].split()) - 1 for i in idx)
    if n_idx != counts[3]:
        raise MergeError('%s: %d indices, but POINT_COUNTS says %d' % (name, n_idx, counts[3]))
    return pc[0], counts, vt, idx


def fmt(v):
    return ('%.6f' % v).rstrip('0').rstrip('.') if v else '0'


def position_text(pos):
    return ' '.join(fmt(v) for v in pos)


def anim_trans(pos):
    p = position_text(pos)
    return 'ANIM_trans %s %s 0 0 no_ref' % (p, p)


# ---- 4x4 transforms for ATTR_manip_drag_rotate ------------------------------
def mat_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def mat_trans(x, y, z):
    return [[1, 0, 0, x], [0, 1, 0, y], [0, 0, 1, z], [0, 0, 0, 1]]


def mat_rot(axis, deg):
    """Right-handed rotation about axis (as X-Plane's ANIM_rotate)."""
    n = math.sqrt(sum(c * c for c in axis)) or 1.0
    x, y, z = (c / n for c in axis)
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    t = 1 - c
    return [[t * x * x + c, t * x * y - s * z, t * x * z + s * y, 0],
            [t * x * y + s * z, t * y * y + c, t * y * z - s * x, 0],
            [t * x * z - s * y, t * y * z + s * x, t * z * z + c, 0],
            [0, 0, 0, 1]]


def at_zero(keys):
    """Interpolate [(value, output)] at dataref value 0 (clamped)."""
    keys = sorted(keys, key=lambda k: k[0])
    if 0 <= keys[0][0]:
        return keys[0][1]
    for (v1, o1), (v2, o2) in zip(keys, keys[1:]):
        if v1 <= 0 <= v2:
            f = (0 - v1) / (v2 - v1) if v2 != v1 else 0
            return [a + (b - a) * f for a, b in zip(o1, o2)] if isinstance(o1, list) \
                else o1 + (o2 - o1) * f
    return keys[-1][1]


def fix_drag_rotate(cmds, pos):
    """Rewrite centre and axis of every ATTR_manip_drag_rotate in cmds to
    absolute coordinates; cmds are wrapped in ANIM_trans <pos>."""
    stack, m = [], mat_trans(*pos)
    out, i = [], 0
    while i < len(cmds):
        line = cmds[i]
        w = line.split()
        k = w[0] if w else ''
        if k == 'ANIM_begin':
            stack.append(m)
        elif k == 'ANIM_end':
            m = stack.pop()
        elif k == 'ANIM_trans':
            f = [float(x) for x in w[1:7]]
            v = [float(x) for x in w[7:9]] if len(w) >= 9 else [0.0, 0.0]
            m = mat_mul(m, mat_trans(*at_zero([(v[0], f[0:3]), (v[1], f[3:6])])))
        elif k == 'ANIM_rotate':
            f = [float(x) for x in w[1:6]]
            v = [float(x) for x in w[6:8]] if len(w) >= 8 else [0.0, 0.0]
            m = mat_mul(m, mat_rot(f[0:3], at_zero([(v[0], f[3]), (v[1], f[4])])))
        elif k in ('ANIM_rotate_begin', 'ANIM_trans_begin'):
            axis, keys, j = [float(x) for x in w[1:4]], [], i + 1
            while cmds[j].split()[0] not in ('ANIM_rotate_end', 'ANIM_trans_end'):
                kw = [float(x) for x in cmds[j].split()[1:]]
                keys.append((kw[0], kw[1] if k == 'ANIM_rotate_begin' else kw[1:4]))
                j += 1
            if k == 'ANIM_rotate_begin':
                m = mat_mul(m, mat_rot(axis, at_zero(keys)))
            else:
                m = mat_mul(m, mat_trans(*at_zero(keys)))
        elif k == 'ATTR_manip_drag_rotate':
            # cursor x y z dx dy dz angle1 angle2 lift v1min v1max v2min v2max dr1 dr2 tooltip
            a = [float(x) for x in w[5:8]]
            centre = [m[r][3] for r in range(3)]
            axis = [sum(m[r][c] * a[c] for c in range(3)) for r in range(3)]
            indent = line[:len(line) - len(line.lstrip())]
            rest = line.split(None, 8)[8]          # angle1 ... dr2 tooltip, as written
            line = indent + '\t'.join([k, w[1]] + ['%.6f' % x for x in centre + axis] + [rest])
        out.append(line)
        i += 1
    if stack:
        raise MergeError('unbalanced ANIM_begin/ANIM_end')
    return out


def command_lines(lines, vt, idx):
    """The command section: everything after the last VT/IDX line."""
    return lines[max(vt + idx) + 1:]


def obj_payload(lines, name, vt_base, idx_base):
    """Vertices, indices and the manipulator commands of one tablet OBJ."""
    _, counts, vt, idx = parse(lines, name)
    new_vt = [lines[i].strip() for i in vt]
    indices = [int(x) + vt_base for i in idx for x in lines[i].split()[1:]]
    new_idx = []
    for k in range(0, len(indices), 10):
        chunk = indices[k:k + 10]
        if len(chunk) == 10:
            new_idx.append('IDX10 ' + ' '.join(map(str, chunk)))
        else:
            new_idx += ['IDX %d' % x for x in chunk]
    cmds, manip = [], False
    for l in command_lines(lines, vt, idx):
        w = l.split()
        if not w or w[0].startswith('#') or w[0] in DROP:
            continue
        if w[0].startswith('ATTR_manip_'):
            manip = w[0] != 'ATTR_manip_none'
        if w[0] == 'TRIS':
            if not manip:
                continue                    # visible geometry only, no click area
            indent = l[:len(l) - len(l.lstrip())]
            cmds.append('%sTRIS %d %s' % (indent, int(w[1]) + idx_base, w[2]))
        else:
            cmds.append(l.rstrip())
    begins = sum(1 for c in cmds if c.split()[:1] == ['ANIM_begin'])
    ends = sum(1 for c in cmds if c.split()[:1] == ['ANIM_end'])
    if begins != ends:
        raise MergeError('%s: unbalanced ANIM_begin/ANIM_end' % name)
    if not any(c.split()[:1] == ['TRIS'] for c in cmds):
        raise MergeError('%s: no click areas found' % name)
    return counts, new_vt, new_idx, cmds


def merged_position(lines):
    """The position stored in an existing merge block, or None."""
    for l in lines:
        if l.strip().startswith(MARK_BEGIN):
            w = l.split('position')
            return tuple(float(x) for x in w[1].split()) if len(w) == 2 else ()
    return None


def merge(cockpit, tablet_objs, pos, dry_run=False, log=print):
    """Append the click areas of `tablet_objs` to `cockpit`, placed at `pos`.

    Returns True if it changed (or would change) the cockpit OBJ."""
    lines, newline = read_obj(cockpit)
    old = merged_position(lines)
    if old is not None:
        if old and all(abs(a - b) < 1e-6 for a, b in zip(old, pos)):
            log('%s: tablet click areas already merged, not changed' % cockpit.name)
            return False
        raise MergeError('%s: tablet click areas are already merged at position %s. Restore '
                         '%s%s first, then run again.'
                         % (cockpit.name, position_text(old) if old else '(unknown)',
                            cockpit.name, BACKUP_SUFFIX))
    pc, counts, vt, idx = parse(lines, cockpit.name)
    nv, ni = counts[0], counts[3]
    all_vt, all_idx = [], []
    cmds = ['%s position %s' % (MARK_BEGIN, position_text(pos)), 'ATTR_manip_none',
            'ATTR_draw_disable', 'ATTR_no_cockpit', 'ATTR_no_solid_camera',
            'ANIM_begin', anim_trans(pos)]
    for obj in tablet_objs:
        olines, _ = read_obj(obj)
        ocounts, new_vt, new_idx, ocmds = obj_payload(olines, obj.name, nv, ni)
        all_vt += new_vt
        all_idx += new_idx
        cmds += fix_drag_rotate(ocmds, pos) + ['ATTR_manip_none', 'ATTR_no_cockpit']
        nv += ocounts[0]
        ni += ocounts[3]
    cmds += ['ANIM_end', 'ATTR_manip_none', MARK_END]

    while lines and not lines[-1].strip():
        lines.pop()
    lines += cmds                                   # commands go last,
    lines[max(idx) + 1:max(idx) + 1] = all_idx      # indices after the last index line,
    lines[max(vt) + 1:max(vt) + 1] = all_vt         # vertices after the last VT line
    lines[pc] = 'POINT_COUNTS %d 0 0 %d' % (nv, ni)
    parse(lines, cockpit.name)                      # sanity check of the result

    log('%s: merging tablet click areas at %s m (+%d vertices, +%d indices)'
        % (cockpit.name, position_text(pos), nv - counts[0], ni - counts[3]))
    if dry_run:
        return True
    backup = cockpit.with_name(cockpit.name + BACKUP_SUFFIX)
    if not backup.exists():
        shutil.copy2(cockpit, backup)
        log('  backup: %s' % backup.name)
    cockpit.write_bytes((newline.join(lines) + newline).encode('latin-1'))
    return True


def place(src, dst, pos, dry_run=False, log=print):
    """Copy a tablet OBJ, with its command section wrapped in ANIM_trans <pos>."""
    lines, newline = read_obj(src)
    _, _, vt, idx = parse(lines, src.name)
    head = lines[:max(vt + idx) + 1]
    cmds = command_lines(lines, vt, idx)
    while cmds and not cmds[-1].strip():
        cmds.pop()
    out = head + ['ANIM_begin', anim_trans(pos)] + fix_drag_rotate(cmds, pos) + ['ANIM_end']
    log('write %s (placed at %s m)' % (dst, position_text(pos)))
    if not dry_run:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((newline.join(out) + newline).encode('latin-1'))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('aircraft', type=Path)
    ap.add_argument('--cockpit-obj', type=Path, required=True,
                    help='the cockpit OBJ, relative to the aircraft folder')
    ap.add_argument('--position', type=float, nargs=3, required=True, metavar=('X', 'Y', 'Z'),
                    help='tablet centre in metres, in the cockpit OBJ\'s coordinates')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    aircraft = args.aircraft.expanduser().resolve()
    cockpit = aircraft / args.cockpit_obj
    package = Path(__file__).resolve().parent
    objs = [package / n for n in TABLET_OBJS]
    for p in [cockpit] + objs:
        if not p.is_file():
            sys.exit('error: %s not found' % p)
    try:
        merge(cockpit, objs, args.position, args.dry_run)
    except MergeError as e:
        sys.exit('error: %s' % e)
    if args.dry_run:
        print('dry run, nothing changed')
    else:
        print('done - make sure the tablet objects are NOT "Clickable" in the .acf')


if __name__ == '__main__':
    main()
