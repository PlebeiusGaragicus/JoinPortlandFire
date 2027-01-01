ENGINE 9 - DROP-IN RECORDINGS
=============================

Put your own recordings in this folder with exactly these names, then restart the simulator.
No code changes. Each file is optional and works on its own.

  engine9_idle.wav   Replaces the idle loop.       Engine warm, parked, steady idle.
  engine9_load.wav   Replaces the under-load loop. Engine working: high idle, pumping, or a steady pull.
  siren_wail.wav     Replaces the siren in WAIL mode only. YELP, PHASER and the air horn stay synthesized.

Delete a file (and its .import file, if Godot made one) to go back to the built-in sound.


FILE FORMAT
  Uncompressed PCM WAV, 16 or 24-bit, mono or stereo, 44.1 or 48 kHz.
  Phones usually save .m4a. Renaming it to .wav will not work. Convert it on a Mac in Terminal:

      afconvert -f WAVE -d LEI16@44100 -c 1 "My Recording.m4a" engine9_idle.wav


RECORDING
  - 10 to 30 seconds at ONE steady engine speed. The simulator does the revving by changing pitch.
  - Trim off handling noise, talking, and any engine start or stop at either end.
  - Turn off noise reduction if the app has it. It treats a diesel as noise.
  - Hold the phone 6 to 10 ft away, out of the wind and the exhaust stream. Lower the
    recording level if the meter hits red.
  - For the siren, record whole wail cycles, start to end. Protect your hearing.
  - Record from a safe position with the crew's OK. Never while you are driving.

  You do not need to make a perfect loop: the simulator crossfades the end into the start
  and matches the volume of the engine recordings to the built-in ones.


PITCH
  The idle recording plays at its natural pitch at about 1030 RPM on the simulator's tachometer
  and lower at idle (0.88x at 680 RPM, up to 1.38x at 2150 RPM). The load recording runs from
  0.78x to 1.55x and is natural at about 1100 RPM. To change this, edit IDLE_PITCH and LOAD_PITCH
  at the top of godot_sim/scripts/audio_manager.gd.


BUILT-IN SOUNDS
  ../engine9_diesel_idle.wav and ../engine9_diesel_load.wav are cut from real CC0 1.0
  recordings (Internet Archive, GOLD_TAPE_40_Motors) by scripts/prepare_real_diesel_audio.py.
  They are real engines, but not Engine 9.
