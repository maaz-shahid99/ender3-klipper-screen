"""What has to be true before the printer is asked to do something.

Each need looks at the printer and returns nothing when all is well, or an alert: (title, text) or (title, text, button, what it does).
The button is the first step the person should take, and only there if the screen can do it safely. A need with `anyway` is a question:
its button carries on. Every command goes through App.do or App.run with the name of a row in NEEDS: nothing is sent while a need is missing."""
import re


def no_print(body='This has to wait until the print has ended.'):
    return lambda a, *_: ('Print is running', body) if a.P.active else None


def not_printing(a, *_):
    if a.P.job == 'printing': return 'Print is running', 'Pause it first. Moving filament now would ruin the part.'


def no_drying(body='Take the filament off the bed and stop drying first.'):
    return lambda a, *_: ('Drying is on', body, 'Stop drying', lambda: a.run('STOP_DRYING', need='any')) if a.P.drying() else None


def free(a, *_):
    """Something else, such as Mainsail, gave the printer work. Ours would only wait in line, and the screen would seem stuck."""
    if a.foreign and not a.P.active: return 'Printer is busy', 'It is doing something that was started elsewhere. Wait until it has finished.'


def homed(a, axis=None, *_):
    h = a.P.g('toolhead', 'homed_axes', '')
    if not (axis in h if axis else a.P.homed()): return a.home_first()


def bed_clear(a, *_):
    if a.part_on: return 'Bed clear?', 'Take the last part off first. Homing lowers the probe in the middle of the bed.'
bed_clear.anyway = 'Yes, home'


def place_known(a, *_):
    """The motors go off in a long pause. Homing would drive the probe into the part, so that is never offered."""
    if not a.P.homed(): return 'Place is lost', "The motors went off in the pause, so this print can't go on. Don't home with the part on the bed.", 'Cancel it', lambda: a.job('cancel', 'Cancelling')


def nozzle_hot(a, *_):
    P = a.P; n, nt = P.nozzle
    if P.g('extruder', 'can_extrude', True) or P.g('idle_timeout', 'state') == 'Idle' and P.restores_heat: return
    t = round(a.hot or a.conf['load_temp'])
    if nt >= P.min_melt: return 'Nozzle is cold', 'It is %d° and still heating to %d°. Press Resume again when it is hot.' % (round(n), nt)
    return 'Nozzle is cold', 'Heat it to %d° first. Then press Resume again.' % t, 'Heat', lambda: a.warm(t)


def filament(a, *_):
    if a.P.no_filament(): return 'No filament seen', 'The filament sensor sees nothing. Load filament first.', 'Load', a.load_filament
filament.anyway = 'Go on'


def load_heat(a, *_):
    P = a.P; t = a.conf['load_temp']; top = P.setting('extruder', 'max_temp') or 999
    if P.nozzle[1] >= max(t - 1, P.min_melt + 3) and P.nozzle[1] <= top: return
    if t < P.min_melt + 3: return 'Heat set too low', 'load_temp is %d°, but Klipper moves plastic only from %d°. Set a higher load_temp in blueprint.conf.' % (t, P.min_melt)
    if t > top: return 'Heat set too high', 'load_temp is %d°, but this nozzle may reach only %d°. Set a lower load_temp in blueprint.conf.' % (t, top)


def purge_heat(a, *_):
    m = re.search(r'TEMP\s*<\s*(\d+)\s+or\s+TEMP\s*>\s*(\d+)', a.P.macro_text('PURGE_LINE')); t = a.conf['load_temp']
    if m and not int(m[1]) <= t <= int(m[2]): return 'Heat does not fit', 'load_temp is %d°. The purge line takes %s to %s°. Change one of them.' % (t, m[1], m[2])


def can_print(a, *_):
    if 'virtual_sdcard' not in a.P.cfg: return 'Not set up', dict((n, h) for n, _, h in a.P.setup())['Print from the screen']


def file_there(a, path, *_):
    if a.P.files is not None and path not in (f['path'] for f in a.P.files): return 'File is gone', 'It was deleted or renamed. Go back and choose another one.'


def fits(a, path, *_):
    """A file made for another printer stops partway, when Klipper refuses its temperature or height."""
    m = a.P.meta.get(path) or {}
    for k, h, n in (('first_layer_extr_temp', 'extruder', 'nozzle'), ('first_layer_bed_temp', 'heater_bed', 'bed')):
        top = a.P.setting(h, 'max_temp')
        if top and (m.get(k) or 0) > top: return 'Too hot for it', 'This file heats the %s to %d°. Klipper allows %d° here, so it would stop.' % (n, m[k], top)
    z = a.P.g('toolhead', 'axis_maximum', [0, 0, 0])[2]
    if z and (m.get('object_height') or 0) > z: return 'Too tall for it', 'The part is %d mm tall. This printer reaches %d mm, so it would stop.' % (round(m['object_height']), z)
fits.anyway = 'Print anyway'


def in_reach(a, by, *_):
    """Nozzle height, moved by this much."""
    if not a.P.homed(): return
    z = a.P.g('toolhead', 'position', [0, 0, 0])[2] + by; lo, hi = a.P.g('toolhead', 'axis_minimum', [0, 0, -99])[2], a.P.g('toolhead', 'axis_maximum', [0, 0, 999])[2]
    if by < 0 and z < lo or by > 0 and z > hi: return "Can't go %s" % ('lower' if by < 0 else 'higher'), 'This is the end of the travel in printer.cfg.'


def testing(a, *_):
    if not a.P.g('manual_probe', 'is_active', False): return 'Test has ended', 'Start the paper test again.'


def macro_homed(a, m, *_):
    """Only its text can be read, so this is a guess and never stops anyone."""
    if not a.P.homed() and a.P.moves_unhomed(m): h = a.home_first(); return h[0], 'This macro seems to move the head, and the printer is not homed.' + h[1][h[1].find('.') + 1:], h[2], h[3]
macro_homed.anyway = 'Run it'


def unchanged(a, *_):
    if (a.versions or {}).get('is_dirty'): return 'Changed by hand', "The program's files were changed on the computer, so Moonraker won't update it. Mainsail can undo those changes."


NO_PRINT, NO_DRYING = no_print(), no_drying()
NEEDS = {
    'any': (),   # safe at any time, or already asked for by the page it belongs to
    'home': (NO_PRINT, NO_DRYING, free, bed_clear),
    'move': (NO_PRINT, free, homed),
    'motors': (NO_PRINT, free),
    'print': (can_print, NO_PRINT, NO_DRYING, free, file_there, fits, filament),
    'resume': (place_known, nozzle_hot, filament),
    'feed': (not_printing, NO_DRYING, free, load_heat),
    'push': (not_printing, NO_DRYING, free),
    'purge': (NO_PRINT, NO_DRYING, free, load_heat, purge_heat),
    'dry': (NO_PRINT, free),
    'cool': (no_print('Cooling down now would ruin it.'),),
    'heat': (no_drying('Stop drying first, then heat for printing.'),),
    'bed': (no_drying('Another bed temperature would end it. Stop drying first.'),),
    'nudge': (in_reach,),
    'level': (NO_PRINT, NO_DRYING, free),
    'paper': (testing,),
    'save': (no_print('Saving restarts Klipper. Do it after the print.'), no_drying('Saving restarts Klipper and would end it.'), free),
    'macro': (NO_PRINT, NO_DRYING, free, macro_homed),
    'update': (no_print('Updating restarts Klipper. Do it after the print.'), no_drying('Updating restarts Klipper and would end it.'), unchanged),
    'restart': (no_print('Restarting now would end it.'),),
}

# What Klipper says when something goes wrong that nobody could know before: (its words, title, text)
SAID = (('extrude below minimum temp', 'Too cold', 'Plastic moves only when the nozzle is hot. Heat it first.'),
        ('extrude only move too long', 'Too long', 'Klipper allows only shorter pushes: max_extrude_only_distance in printer.cfg.'),
        ('move out of range', 'Out of reach', "The printer can't go there. It is past the end of its travel."),
        ('failed to deploy', 'Probe problem', 'The probe did not put its pin out. Check its plug, and that the pin moves freely.'),
        ('failed to raise', 'Probe problem', 'The probe did not pull its pin in. Check that the pin moves freely.'),
        ('failed to verify sensor', 'Probe problem', "The probe doesn't answer. Check its plug and wires."),
        ('triggered prior to movement', 'Probe problem', 'The probe was touched before it moved. Check its pin and its wires.'),
        ('no trigger on', 'Nothing touched', 'The head moved, but its switch or probe was never touched. Check the plug, and that nothing is in the way.'),
        ('still triggered after retract', 'Switch stays on', 'A switch or the probe did not let go after it was touched. Check that it moves freely.'),
        ('samples exceed', 'Uneven taps', 'The probe gave a different height each time. Check that it is tight and its pin is clean.'),
        ('unable to open file', 'File is gone', 'It was deleted or renamed. Go back and choose another one.'),
        ('sd busy', 'Print is running', 'This has to wait until the print has ended.'))
