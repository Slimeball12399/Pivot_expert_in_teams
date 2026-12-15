# Stability measures

**Status:** the scoring is in place (`core/services/ScoresService.py`), and so
is calculating the measures from the samples (`core/services/StabilityAnalysis.py`,
one function per measure below) for the whole talk: the worker's job
`analyse_talk_stability` (`core/tasks.py`) saves each finished talk's
`FullStabilityResult`. The live 5 s windows are not built yet. This file
defines what we measure from the board, why, and how it is scored.

## The data

Every sample, 100 a second (`telemetry.StabilitySample`):

| Field | Sensor | What it is |
|---|---|---|
| `roll`, `pitch` | IMU | Board tilt in degrees: roll is side to side, pitch is front to back. The board fuses accelerometer and gyroscope itself and corrects its own level after calibration. |
| `cop_x`, `cop_y` | Load cells | Centre of pressure (COP): where the speaker's weight pushes on the board, in mm from the board centre (x right, y front). |
| `dist_x`, `dist_y` | MCU | How far the board pushes the balance off (0 when passive). |
| `time` | Board clock | When it was measured (UTC). |

**Signs must match:** positive roll has to mean the right side goes down, the
same side as positive `cop_x`, and positive pitch the same side as positive
`cop_y`. To confirm with the embedded team.

## Before measuring

- **Low-pass filter at 10 Hz** on roll, pitch, `cop_x` and `cop_y`. A
  first-order filter is enough: `y = y + a * (x - y)`, with
  `a = dt / (tau + dt)` and `tau = 1 / (2 * pi * 10)`. Live: run it forwards
  only (about 16 ms of lag). Full talk: run it forwards and then backwards, so
  there is no lag.
- **Keep 100 Hz and 10 Hz fixed.** Noise adds fake movement, so sway speed goes
  up with a higher sample rate or a higher cutoff. Change either and old and
  new values can't be compared.
- **Gaps:** where two samples are more than 20 ms apart (a jump in `seq`), don't
  calculate speed across the gap.

## The measures

### 1. Tilt from level (IMU)

How far the board is from level, in any direction:

```
tilt = arccos(cos(roll) * cos(pitch))
```

Not `roll + pitch`: the two are directions, so they combine like the sides of
a right triangle. Roll 3 deg and pitch 3 deg is about 4.2 deg of tilt, not 6.
For small angles `sqrt(roll^2 + pitch^2)` is almost the same.

Per window:

- **Tilt (how far from level):** standard deviation, lower quartile (25%) and
  upper quartile (75%). No min or max: min is always about 0, because the
  board keeps passing level, and max is a single moment.
- **Roll and pitch on their own (which way):** min, max, mean, standard
  deviation, lower and upper quartile, signed. The mean is the side leaned to
  on average. Here min and max mean something: roll min
  is the furthest left, roll max the furthest right, and the same for pitch
  with back and front. They are still single moments, so one stumble decides
  them: show them, don't score on them.

**Why:** tilt is what wobble-board research measures. Tilt SD on an
instrumented board is repeatable (Laessoe et al. 2019, ICC 0.87) and goes up
while speaking (Li et al. 2026: 3.87 deg speaking vs 3.31 deg in pauses). The
Biodex Stability Index is also tilt from level.

### 2. Sway deviation (load cells)

How far the speaker's weight was from the board centre, on average:

```
sway_deviation = mean(sqrt(cop_x^2 + cop_y^2))     [mm]
```

Measured from the board centre, not from the speaker's own average position
(the usual choice in research): weight held off centre is exactly what tips
the board, even when it is steady.

**Why:** mean distance of the COP is one of the standard sway measures
(Prieto et al. 1996). Measures of how far you lean are reliable, though they
need more data than speed (Lafond et al. 2004), so it is averaged over the
window, never taken from one moment.

### 3. Sway speed (load cells)

How fast the speaker's weight moves: the distance the COP travels, divided by
the time.

```
sway_speed = sum(sqrt(dcop_x^2 + dcop_y^2)) / window_duration     [mm/s]
```

**Why:** mean COP speed ("mean velocity", Prieto et al. 1996) is the most
reliable sway measure there is (Lafond et al. 2004: ICC above 0.90; Raymakers
et al. 2005; Ruhe et al. 2010 review). It needs fewer and shorter trials than
measures of how far you lean.

**Why the COP and not the board or the body:** the COP is what the speaker
controls, and the board tilt is its result. The research evidence is for COP
speed. The centre of mass would be better still, but no sensor measures it,
and estimating it from the COP assumes a fixed floor, which a moving board is not.

### 4. Wrong-way pressure (load cells + IMU)

How much of the time the speaker's weight is on the side the board is already
tipping to, which pushes it further:

```
wrong_way = cop_x * roll + cop_y * pitch > 0
```

Only counted when the board is off level (tilt above a small dead zone) and
the COP is off centre (above a small dead zone), so noise around level doesn't
count. Per window: **% of the time pushing the wrong way**.

**Why:** the board tips toward the side the weight is on. To stop it, the
weight has to go to the other side. This is Pivot's own measure, with no
research reference values: check it on pilot data. It assumes the board turns
about its centre.

### 5. Reaction time (load cells + IMU)

For each wobble: how long from the board starting to tip until the speaker's
weight is on the other side.

- **Start:** the board starts tipping away from level (tilt growing, above the
  dead zone).
- **End:** the COP crosses to the other side of centre (wrong-way pressure ends).

Per window: **the median over all wobbles** (not the mean, so one missed
wobble doesn't skew it), and how many wobbles there were. Wobbles shorter
than a minimum length are noise and left out.

Motor pushes (`dist_x/dist_y` not 0) are wobbles too. They can also be reported
on their own.

**Why:** also Pivot's own measure. The closest research ideas are the delay
between body movement and COP correction, usually estimated by
cross-correlation, and the response latency of the NeuroCom Motor Control
Test for platform pushes. On pilot data, compare it with the cross-correlation
delay between tilt and COP: the two should agree.

Reaction time and wrong-way pressure are two views of the same thing:
reaction time is how long each wrong-way stretch lasts, and wrong-way pressure
is all of them added up. Reaction time is easier to understand ("you react in
0.3 s"); wrong-way pressure is more stable because it doesn't depend on
finding where each wobble starts.

### 6. Time at centre (IMU)

**% of the time** the tilt is below a third of the board's maximum tilt (the
green zone).

**Why:** time in the inner third is what SMARTwobble measures on a wobble
board (Williams & Bentman 2014: ICC 0.71; a change under about 9 percentage
points is noise). It is also the easiest figure for a speaker to understand.

Maximum tilt: **+-4 deg**, 4 deg each way (to confirm with the mechanical team), so the centre
is a tilt below about 1.3 deg. Later it should come from calibration (tilting
fully left, right, front and back), but the board doesn't report it yet.

## What is scored

Each scored measure gets a part score from 0 to 100 from its bands in
`core/stability_ranges.json` (the same format and the same curve as the voice
bands, `core/voice_ranges.json`): 100 inside good, 50 at the edge of medium,
falling towards 0 beyond. The stability score is the mean of the part scores
(`core/services/ScoresService.py`). The bands also give each measure
its colour: good, medium or bad.

| | Measures in the score |
|---|---|
| **Live (5 s window)** | time at centre, sway deviation, sway speed |
| **Full talk** | the same three, plus tilt SD, wrong-way pressure and reaction time |

The full score covers three aspects, two measures each, so none dominates:

| Aspect | Measures |
|---|---|
| Board: how level it stayed | time at centre, tilt SD |
| Weight: where it was and how much it moved | sway deviation, sway speed |
| Control: how the speaker corrected | wrong-way pressure, reaction time |

The live score stays at three: reaction time and wrong-way pressure need more
wobbles than a 5 s window holds (natural sway is about one wobble every 2 to
5 s), and a simple live view distracts the speaker less (focusing on balance
changes how people sway, Donker et al. 2007).

**Shown, not scored:** tilt quartiles; roll and pitch min, max, mean, SD and
quartiles. They show the direction and the detail, but would count "how
level" several more times, and min and max are single moments.

**The bands are reasoned starting values,** not measured on Pivot users: each
one's reasoning is in its `basis` note in the file. The ones for wrong-way
pressure and reaction time are the roughest. Don't change the bands often:
scores from before and after a change can't be compared.

## Left out on purpose

| Measure | Why not |
|---|---|
| Max deviation as a score | One moment decides it. Shown, not scored: `max_deviation`, the furthest the COP got from the board centre (mm), on every window and the whole talk. |
| Edge contacts | Hard to detect on this board. Tilt quartiles and wrong-way pressure cover the same ground. |
| Centre of mass speed | No sensor for it (see sway speed). |
| Ellipse area, frequency measures, entropy, DFA, Lyapunov exponents | The least reliable or need a lot of data (Malmir 2017; Mancini 2012), or have no proven link to losing balance. |
| Made-up game scores | Wii Fit's own balance scores mostly failed reliability and validity tests (Wikstrom 2012). Every measure here is either from research or marked as Pivot's own, to check on pilot data. |

## Starting values (not validated, tune on pilot data)

The code reads them from the `_analysis` entry of `core/stability_ranges.json`,
next to the bands they go with.

| Value | Start | Used in |
|---|---|---|
| Low-pass cutoff | 10 Hz | all |
| Gap limit | 20 ms | sway speed, reaction time |
| Tilt dead zone | 0.2 deg (5% of max tilt) | wrong-way pressure, reaction time |
| COP dead zone | 5 mm | wrong-way pressure, reaction time |
| Shortest wobble | 50 ms | reaction time |
| Maximum tilt | +-4 deg, each way (to confirm) | time at centre |
| Centre zone | below 1/3 of max tilt (about 1.3 deg) | time at centre |

## Things to keep in mind

- **Speaking raises sway for everyone** (Yardley et al. 1999; Dault et al.
  2003; Li et al. 2026). Compare talks with talks, not with standing still.
- **Same board only.** The board's shape sets how hard it is (Molnar et al.
  2021), and COP values in mm depend on its size.
- **Most reliability evidence comes from short clinical trials** on force
  plates and balance devices, not from 5 to 10 minute talks. Check Pivot's own
  repeatability on pilot data (the same people in two sessions).
- **Wrong-way pressure and reaction time are Pivot's own** and need checking
  before anyone relies on them.

## Still needed

- From the embedded or mechanical team: confirmation of the maximum tilt (4
  deg), ideally reported by calibration, and confirmation
  that the roll/pitch and COP axes point the same way.
- The board simulator (`pivot-board-sim`) is for testing the protocol, not
  balance: its tilt is just the COP times 0.04, at the same moment, reaching
  about 1.5 deg with the default settings. Tilt, sway speed and time at centre can be tested
  with it, but wrong-way pressure (always about 100%) and reaction time (no
  reaction to find) can't. That needs a simple balance model in the sim
  later, or real board data.
- The live 5 s windows: calculating, saving and sending each
  `PartialStabilityResult` while the talk records (the calculation itself is
  `StabilityAnalysis.get_short_analysis`).

## References

- Prieto et al. 1996, Measures of postural steadiness, IEEE TBME: https://www.semanticscholar.org/paper/Measures-of-postural-steadiness:-differences-young-Prieto-Myklebust/0919729b995eb61d231a40191a65e8a933ed3837
- Lafond et al. 2004, COP reliability in the elderly: https://www.researchgate.net/publication/8526535
- Raymakers, Samson & Verhaar 2005, The assessment of body sway and the choice of the stability parameter(s), Gait & Posture 21(1)
- Ruhe, Fejer & Walker 2010, COP reliability review, Gait & Posture: https://pubmed.ncbi.nlm.nih.gov/20947353/
- Laessoe et al. 2019, tilt on an instrumented board
- Williams & Bentman 2014, SMARTwobble reliability, Physical Therapy in Sport: https://www.sciencedirect.com/science/article/abs/pii/S1466853X13000692
- Li et al. 2026, Perturbing postural stability affects acoustics, JASA: https://pubs.aip.org/asa/jasa/article/159/6/5491/3395910/Perturbing-postural-stability-affects-acoustic
- Biodex Balance System SD manual (stability index): https://archive.org/download/manual_Biodex_Balance_System_SD_Operation_Service_Manual/Biodex_Balance_System_SD_Operation_Service_Manual.pdf
- Yardley et al. 1999, articulation and sway: https://pubmed.ncbi.nlm.nih.gov/10203311
- Dault, Yardley & Frank 2003: https://www.sciencedirect.com/science/article/abs/pii/S0926641003000582
- Molnar, Zelei & Insperger 2021, rolling balance board: https://royalsocietypublishing.org/doi/10.1098/rsif.2020.0956
- Mancini et al. 2012, ISway: https://pubmed.ncbi.nlm.nih.gov/22913719
- Wikstrom 2012, Wii Fit balance scores
- Donker et al. 2007, sample entropy and attention: https://link.springer.com/article/10.1007/s00221-007-0905-4
- Scoppa et al. 2013, ISPGR stabilometry standards (sampling at least 50 Hz): https://www.sciencedirect.com/science/article/abs/pii/S0966636212002792
