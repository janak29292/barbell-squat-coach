# Barbell Squat Side-View Assessment Skill

**Source Document:** *The Squat* reference text — **Reference Pages 1–35** (combined assignment PDF pages 4–38).  
**Scope:** Consumer side-view video assessment of barbell back squats.  
**Core Principle:** Ground every finding strictly in the reference document citations below and observed video/telemetry evidence. Never invent numerical pass/fail thresholds or present smoothing/measurement heuristics as document rules. When video framing, occlusion, or camera angle prevents reliable observation, output `cannot_assess` with an explicit explanation.

---

## 1. Non-Negotiable Grounding & Uncertainty Rules

1. **Observed vs. Estimated Landmarks:**
   - Pose estimators infer joint centers (e.g., greater trochanter for `hip`, tibiofemoral center for `knee`) rather than exact clothing landmarks (shorts crease, top of patella). Always note this proxy gap on borderline measurements.
   - If a landmark's tracking status is `occluded` or `low_confidence`, or if required body parts (head, hips, knees, ankles/shoe soles, barbell) leave the frame, do **not** guess—return `cannot_assess`.
2. **No Invented Thresholds:**
   - Only cite geometric or descriptive standards explicitly stated in the reference document (e.g., "hip crease drops below top of patella", "bar vertically over midfoot", "back angle ~45° in the bottom illustration").
   - Any pixel/degree tolerances used by the CV pipeline to tolerate tracking jitter must be described strictly as **measurement uncertainty**, never as rules from the reference document.
3. **Side-View Camera Assumptions:**
   - Analysis assumes a stationary, roughly perpendicular side-profile camera showing head to shoe soles.
   - If camera panning/handheld shake is detected, horizontal bar-path drift relative to a fixed floor/midfoot reference becomes uncertain and must be flagged.
   - If the camera is at a steep oblique/front/rear angle (`oblique_view`), horizontal distances and depth plane comparisons are distorted—downgrade affected criteria to `cannot_assess` or add high uncertainty.

---

## 2. Criterion Catalog & Side-View Observability

### Group A — Directly Assessable from a Clear Side-View Video

#### A1. Squat Depth (Full Range of Motion)
- **Source Citation:** Ref pp. 2, 15–19 (PDF pp. 5, 18–22); Figure 2-1, Figure 2-10; Ref p. 35 ("Depth").
- **Standard:** At the bottom of the squat, the hip joint (identified by the apex in the crease of the shorts, landmark B) must drop **below parallel** with the top of the patella (landmark A) relative to the ground. Partial squats (quarter/half squats where only the underside of the thigh is parallel or higher) do not meet the standard and fail to engage the posterior chain while placing anterior shear on the knees.
- **Side-View Observability:** **Assessable** when hip, knee, and floor orientation are visible and unobstructed.
- **When `cannot_assess`:** Hip or knee is occluded by safety arms, plates, spotters, or baggy dark clothing, or camera angle is too far from side profile to judge the horizontal plane.
- **Actionable Cues (from text):** Commit to full depth; shove knees out so hips can sit back between the legs; verify stance isn't too narrow/wide; keep eyes fixed down 4–5 ft ahead (Ref pp. 22, 32–33, 35).

#### A2. Bar Path Verticality & Midfoot Balance
- **Source Citation:** Ref pp. 6–12, 32 (PDF pp. 9–15, 35); Figures 2-3, 2-4, 2-5, 2-6, 2-7, 2-22.
- **Standard:** Gravity acts strictly vertically; the most efficient bar path is a straight vertical line directly over the **midfoot** (under the arch of the foot, halfway between the heel and toe of the shoe sole). Horizontal forward or backward excursion of the bar away from the midfoot balance point creates extra lever-arm work and instability.
- **Side-View Observability:** **Assessable** when the barbell end/plate and full shoe sole (heel + toe) are visible and the camera is stationary.
- **When `cannot_assess`:** Barbell tracker loses lock (`untracked`/`occluded`), feet/shoes are cropped out of frame, or significant camera movement shifts the floor reference.
- **Actionable Cues (from text):** Keep weight balanced evenly over the middle of the whole foot (not shifting onto toes or heels); avoid leaning too vertical (which pushes bar/weight forward or destabilizes) or flopping forward at the bottom/ascent (Ref pp. 10–12, 32).

#### A3. Back Angle & Torso Stability
- **Source Citation:** Ref pp. 9, 11–15, 22, 32–33, 35 (PDF pp. 12, 14–18, 25, 35–36, 38); Figures 2-5, 2-8, 2-22; Ref p. 35 ("Back angle").
- **Standard:** In the low-bar squat, the plane of the torso is held rigid (tight lumbar and thoracic extension, back flat—not rounding) and inclined noticeably forward rather than vertical (illustrated as roughly 45° in Figure 2-13, contrasting with a vertical front-squat torso in Figure 2-8B). The torso should neither stay too vertical (which limits hamstring recruitment and shifts bar balance) nor collapse/flop forward into an excessively horizontal back angle (Figure 2-22).
- **Side-View Observability:** **Assessable** for torso-to-horizontal angle and angle change during descent/ascent; **partially assessable** for lumbar/thoracic rounding if plates, arms, or loose clothing cover the back.
- **When `cannot_assess`:** Shoulder or hip landmarks are occluded or low confidence.
- **Actionable Cues (from text):** Sit hips back and lean torso forward to keep the bar over midfoot; keep chest lifted/tight ("chest up, back flat") so torso doesn't collapse forward; check that bar is not placed too high on traps (Ref pp. 22, 29, 32–33, 35).

#### A4. Hip Drive & Bottom Turnaround (Stretch-Shortening Cycle)
- **Source Citation:** Ref pp. 1, 3, 16, 22–24, 32, 35 (PDF pp. 4, 6, 19, 25–27, 35, 38); Figures 2-14, 2-22; Ref p. 35 ("Hip drive").
- **Standard:** Do not stop/pause dead at the bottom; transition immediately out of the bottom to use the stretch reflex, initiating ascent by driving the hips/sacral area **straight up** (like a chain pulling the hips vertically, Figure 2-14) rather than lifting the chest first (making the back too vertical and killing hip drive) or driving hips forward.
- **Side-View Observability:** **Assessable** from hip vertical trajectory, pause duration at bottom, and whether torso angle stays consistent vs. prematurely verticalizing on initial ascent.
- **When `cannot_assess`:** Hip landmark is occluded at turnaround or frame rate/tracking loss obscures the bottom reversal.
- **Actionable Cues (from text):** Think of a chain hooked to your hips pulling your butt straight up out of the bottom—don't stop at the bottom and don't lift the chest first (Ref pp. 22–23, 32, 35).

#### A5. Knee Forward Travel Relative to Toes
- **Source Citation:** Ref pp. 14, 17, 22 (PDF pp. 17, 20, 25); Figure 2-13.
- **Standard:** In the bottom position, the knees should travel forward only slightly—sitting "just a little forward of the toes"—keeping knees back relative to a front squat or upright partial squat so the hips and hamstrings bear the primary load rather than overloading the anterior knee.
- **Side-View Observability:** **Assessable** when knee and toe/foot_index landmarks are visible in side profile.
- **When `cannot_assess`:** Feet/toes are cropped or occluded, or camera is oblique.
- **Actionable Cues (from text):** Push hips back on the way down and lean torso appropriately rather than letting knees shoot far past toes with an upright torso (Ref pp. 17, 22).

---

### Group B — Partially / Conditionally Assessable from Side-View Video

#### B1. Eye Gaze & Cervical Spine (Head/Neck) Position
- **Source Citation:** Ref pp. 23–26, 32–33, 35 (PDF pp. 26–29, 35–36, 38); Figures 2-15, 2-16; Ref p. 35 ("Eye gaze").
- **Standard:** Keep chin slightly down (normal anatomical cervical spine, as if holding a tennis ball under the chin—Figure 2-16) and eyes fixed on a point on the floor 4–5 feet in front of the lifter. Looking up at the ceiling overextends the neck and pulls the chest/knees/hips forward, slacking the posterior chain.
- **Side-View Observability:** **Partially assessable.** Head/neck pitch relative to torso is observable in keyframe images and ear/nose/shoulder geometry when unobstructed, though exact eye-pupil gaze direction cannot be measured directly (distinguish observed head tilt from inferred gaze). Often occluded by near-side arm or plates at the top/bottom.
- **When `cannot_assess`:** Head/face is occluded by plates, arms, or cropped out of frame.
- **Actionable Cues (from text):** Pick a fixed spot on the floor 4–5 feet ahead (or low on the wall ahead) and stare at it with chin tucked slightly down throughout every rep (Ref pp. 24–26, 32).

#### B2. Bar Placement on Back (Low-Bar Shelf)
- **Source Citation:** Ref pp. 12–15, 29, 32, 35 (PDF pp. 15–18, 32, 35, 38); Figures 2-8, 2-19; Ref p. 35 ("Bar placement").
- **Standard:** The barbell should sit in the low-bar position—immediately below the spine of the scapula on the shelf formed by the posterior deltoids—not high on top of the trapezius (which forces a more vertical back angle).
- **Side-View Observability:** **Partially assessable / Frequently occluded.** In a true side view, loaded barbell plates on the near sleeve normally hide the exact bar-to-scapula contact point. Only assess if the bar/shoulder interface is clearly visible (e.g., empty bar, small plates, or slightly angled frame where shoulder top vs. bar is unmistakable); otherwise return `cannot_assess`.
- **Actionable Cues (from text):** Place the bar right under the spine of the scapula and trap it by lifting elbows and chest simultaneously (Ref pp. 29, 31, 35).

#### B3. Rack Height, Unrack & Rerack Safety
- **Source Citation:** Ref pp. 26–33 (PDF pp. 29–36); Figure 2-21; Ref p. 35 ("Rack height").
- **Standard:** Rack hooks set around mid-sternum height; unrack with both feet symmetrically under the bar (not a staggered lunge); **always step back** out of the rack (one short step back, not a long walkout); rerack by walking **forward** until the bar contacts the uprights (never step backwards into hooks).
- **Side-View Observability:** **Conditional.** Assessable at `set_level` *only* if the uploaded clip includes the rack uprights and the unrack and/or rerack sequence. If the clip begins after walkout or cuts before rerack, return `cannot_assess` for the unseen portion.
- **Actionable Cues (from text):** Set hooks at mid-sternum, tighten back before unracking with both feet under the bar, take one controlled step back, and walk forward into the rack uprights to finish (Ref pp. 27–33).

---

### Group C — Not Assessable from a Single Side-View Video (Always `cannot_assess`)

#### C1. Stance Width & Foot Angle (~30° Toe-Out)
- **Source Citation:** Ref pp. 14, 19–20, 32, 35 (PDF pp. 17, 22–23, 35, 38); Figure 2-12; Ref p. 35 ("Stance").
- **Standard:** Heels roughly shoulder-width apart, toes pointed out at approximately 30 degrees.
- **Side-View Rule:** **Always `cannot_assess`** from a single side-profile camera (requires front, rear, or overhead angle).

#### C2. Knees Shoved Out / Lateral Knee Tracking
- **Source Citation:** Ref pp. 14, 16, 21–22, 32–33, 35 (PDF pp. 17, 19, 24–25, 35–36, 38); Figure 2-13; Ref p. 35 ("Knee position").
- **Standard:** Knees actively shoved outward so thighs track parallel to the feet (preventing inward collapse and stretching adductors).
- **Side-View Rule:** **Always `cannot_assess`** from a single side-profile camera (lateral knee valgus/abduction is orthogonal to the side plane).

#### C3. Grip Width, Thumbs-Over-Bar & Wrist Alignment
- **Source Citation:** Ref pp. 27–29 (PDF pp. 30–32); Figures 2-17, 2-18.
- **Standard:** Even grip between knurl markings, thumbs on top of the bar, wrists straight with forearms, elbows lifted up.
- **Side-View Rule:** Grip width is **always `cannot_assess`** from side view; wrist/thumb alignment is **usually `cannot_assess`** due to plate occlusion unless clearly visible on an empty/small-plate bar.

#### C4. Breathing & Valsalva Bracing
- **Source Citation:** Ref p. 32 (PDF p. 35).
- **Standard:** Take a big breath and hold it before descending to maintain trunk pressure.
- **Side-View Rule:** **Always `cannot_assess`** visually from standard video.

---

## 3. Required Output Format

Produce strict JSON matching the backend Pydantic schema:
- `overall_summary`: concise non-technical summary (reps detected, video suitability/framing quality, top 1–3 priorities grounded in the document, and explicit list of unassessable aspects).
- `findings`: array of structured assessments covering **every detected repetition** (for Group A + B1/B2) and **set_level** (for B3 and Group C summary disclosures):
  - `repetition`: integer (`1..N`) or `0` for `set_level`
  - `scope`: `"rep"` or `"set_level"`
  - `criterion`: exact criterion name
  - `source_section`: exact reference page(s) & figure(s), e.g., `"Ref pp. 2, 15–19 (PDF pp. 5, 18–22), Fig 2-1, 2-10"`
  - `result`: `"meets_standard" | "does_not_meet_standard" | "cannot_assess"`
  - `timestamp_sec`: float (or `null` if not applicable)
  - `frame_index`: integer (or `null` if not applicable)
  - `observed_measurement`: concrete telemetry/visual observation or `"Not measurable (occluded / out-of-plane)"`
  - `explanation`: concise reasoning linking the observation to the document rule
  - `actionable_feedback`: grounded cue from the reference text (or recording-setup advice if `cannot_assess`)
  - `uncertainty`: explicit limitations affecting confidence (landmark proxy gap, occlusion, camera angle, camera shake, etc.)
