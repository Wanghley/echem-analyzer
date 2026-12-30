# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
uses [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`, tagged `vMAJOR.MINOR.PATCH`.

## [Unreleased]

## [0.6.2] - 2026-12-30

A session file that a copy or a cloud sync left incomplete now opens, and says what it could not recover.

**Updating from 0.6.0?** 0.6.1 was never published on its own, so this release also brings everything listed under
[0.6.1 in the changelog](https://github.com/Wanghley/echem-analyzer/blob/main/CHANGELOG.md#061---2026-11-15). **Some results differ from 0.6.0**
(sample concentrations with saturating standards, the automatically chosen model, detection limits): read *Numbers that may change* there.

### Added
- **PSTrace's operator notes** are read from `.pssession` files and shown in *Measurements*, the project tree and the report.

### Fixed
- **A `.pssession` that ends early no longer fails to open** with a parser error. Every complete run is read and the run the cut went through is rebuilt from
  the raw data PSTrace stores beside the plotted curve. A message says what may be missing, and the **Checks** column, the report and `echem-analyzer qc`
  mark the affected runs: a warning when all points are there (restored ones do not have PSTrace's smoothing), an error when some are not.
  Your file is not changed. Runs saved after the cut leave no trace, so open the original in PSTrace and save it again if you can.
- **Adding a folder** that holds a measurement as both `.csv` and `.pssession` under one name no longer loads it twice: the file that holds everything is
  loaded and the other is named in the status bar. Files you choose yourself are always loaded.
- **Files that cannot be read** (empty, not a PalmSens session, damaged in the middle, no data) say so in words instead of showing the parser's error.
- **Text in PDFs made without a window on Windows** (`echem-analyzer report` and `datasheet`): the text came out empty because no fonts were loaded.

## [0.6.1] - 2026-11-15

Numbers you can trust: seven places where two numbers the app showed could disagree are fixed, a calibration is judged more carefully, and the app leaves a trace when something goes wrong.
Because these are corrections, **some results change** (the first section says which), and a project saved by an earlier version still opens (this is now tested with a file from each release).

### Numbers that may change

A study you already have can give different numbers after updating. In each of these cases the new number is the one that is consistent with the rest of the report.

- **Sample concentrations**, when the top standards of a calibration saturate and *Use only the linear range* is on (the default). Samples are now read off the line that gives the sensitivity you report,
  and marked *extrapolated* beyond its range. In a test case a 30 µA sample read 56 µM before and 15 µM now. Samples inside a straight calibration are unchanged.
- **The model that "Automatic" picks** for a calibration with few standards: a straight line is kept unless a curve is clearly better (a curve was chosen for 40 % of simulated 6-point straight-line calibrations before, 8 % now).
- **Detection and quantification limits** in the study report, the variant comparison and the datasheet: they use the factor stored in the project, not the one in this computer's Settings. LOQ is 10σ/S whatever
  the LOD factor (it was 10/3 of the LOD factor in the Study tab, so 11σ/S with 3.3). New standard-addition analyses start from 3σ/S instead of 3.3σ/S; analyses you have saved keep theirs.
- **Numbers added with "Add all of this technique"** for measurements you had not opened: they now use the settings shown on screen instead of the defaults.
- **Spike recovery**, only where you set the new *unspiked* role on a response. Otherwise recovery is as before.
- Not numbers, but you will see them: new installs use the colour-blind-safe plot palette (a palette chosen in Settings is kept), and saved figures are always the light print version.

For a clean, linear calibration nothing changes: the study numbers of projects written by 0.4.0, 0.5.0, 0.5.1, 0.5.2 and 0.6.0 are identical before and after.

### Added
- **Ctrl/⌘ + 1 … 7 go to the tabs** (also in the View menu), and **Export data package** is in the toolbar's Export menu with the other exports.
- **Old projects are tested.** A project written by 0.4.0, 0.5.0, 0.5.1, 0.5.2 and 0.6.0 (made by each release's own code) is opened by the test suite with everything checked: the data,
  the settings, the sensor study and the report, in the window and after saving again. Project loading also has a migration step for the day the format changes.
- **An error log and "Copy diagnostics".** The installed app has no console, so an exception inside a window, a Qt warning or a hard crash left no trace. The app now keeps a small
  rotating log (and a `crash.log`) in its folder next to the presets, an unexpected error shows a dialog with the details instead of vanishing, and **Copy diagnostics**
  (in that dialog and in *Help ▸ About*, next to *Open log folder*) copies the version information, the error and the end of the log for a bug report. Nothing is sent anywhere.
- **A license.** The [Echem Analyzer License](LICENSE) is the MIT License with one added condition: work that you publish or share and that used the
  software must cite it, with the version used (use that stays inside your own organisation needs no citation). `CITATION.cff` gives GitHub's *Cite this
  repository* button; *Help ▸ About* has **Copy citation** and **Copy BibTeX**; every report says how to cite, and a datasheet has a "Cite as" row. The license is
  in the macOS disk image, the Windows zip (and shown by the installer) and the Debian package.

### Fixed
- **Small things in the window.** The start-page hint ("Open a project, or add data files…") no longer stays in the status bar after data is loaded; an empty standard-addition tab says that
  none of the loaded measurements is a CA run (instead of asking you to open a file you have already opened) and uses the theme's colour; the corrected-signal axis in the peak analysis
  has its unit; and the peak current, charge and apparent capacitance of a CV run are three plots with an axis each, instead of charge and capacitance sharing one plot with two axes.
- **The effective capacitance of an impedance fit is named after the formula it uses.** It was labelled "Brug" but computed (Q·Rct^(1−n))^(1/n), which is the Hsu–Mansfeld
  value (time constants distributed normal to the electrode). The analysis now shows both, *C effective (Hsu–Mansfeld)* and *C effective (Brug)*, the latter being
  Q^(1/n)·(1/Rs + 1/Rct)^((n−1)/n) for time constants distributed along the surface. The number sent to the study is unchanged (Hsu–Mansfeld).
- **Saved figures are the print version, whatever theme is on screen.** *Export analysis…* in the standard-addition tab and the Save button on a plot's toolbar saved the
  figure as it looked on screen, so in dark mode you got a dark PNG or SVG at screen resolution. Both now redraw the figure in the light palette and your plot style at the
  export resolution from Settings, and the toolbar Save offers PNG, SVG and PDF (PDF text is embedded as TrueType so it stays editable). This covers the analysis,
  standard-addition, voltammetry, electrode, compare and sensor-study plots.
- **Spike recovery in real samples.** Recovery was found ÷ added, so analyte already in a sample (CSF, sweat, serum) counted as recovered and inflated it: 2 µM already there
  plus 10 µM added, 9.6 µM of it found, read 116 % instead of 96 %. Set the Role of the unspiked measurement to the new **unspiked** (replicates are averaged) and the
  recovery is (found − unspiked) ÷ added; the sample table lists it, the report says how the recovery was made, and a background below the detection limit is flagged.
  Without an unspiked response nothing changes.
- **One LOD factor, and a project keeps its own.** A standard-addition analysis started from 3.3σ/S while the sensor study used 3σ/S, and the study report, the variant
  comparison and the datasheet took the factor from *this computer's* Settings (or ignored it), so the same project could report different detection limits on two
  computers, or on one datasheet and one report. The factor in *Settings ▸ Analysis* (3 by default) is now the starting value of every new analysis, a project stores the
  factor it was analysed with and uses it for every quantity, the variant comparison and the datasheet, and the datasheet says which factor it used. The LOQ factor is its own
  setting (10 by default) instead of 10/3 of the LOD factor. *New standard-addition analyses start from 3σ/S instead of 3.3σ/S; saved ones keep what they stored.*
- **The report can no longer disagree with the study table.** A number sent to the study kept its value, but the report re-ran the analysis with whatever settings
  the measurement had *now*, so changing a window or baseline after sending gave a report whose figure and settings did not match the number in the table. Each number
  now keeps the settings it was computed with and the report uses them. If settings change afterwards, the rows are marked ↻ in the Responses table and
  **Update changed numbers** recomputes them in one step, keeping what you typed (concentration, electrode, role, note). Projects from before this version have no
  snapshot and behave as they did.
- **"Add all of this technique" now uses the settings you tuned.** It ran the analysis on every other measurement with *that measurement's* settings, which for any
  measurement you had not opened are the defaults, so tuning a window or baseline on one DPV and adding all of them silently gave the others different
  numbers (and a report that re-ran them with the same defaults). The settings on screen are now applied to all of them and remembered for each. If some measurements
  have settings of their own, it asks whether to replace them or keep them.
- **Samples are now read off the same line as the reported sensitivity.** With *Use only the linear range* on (the default), the sensitivity, LOD and LOQ came from
  the linear range but samples were read off a line through *every* standard. When the top standards saturate, that line bends, so a sample's concentration did
  not match the sensitivity you reported (in a test with a 2 µA/µM line that saturates above 20 µM, a 30 µA sample read 56 µM instead of 15 µM). Now one line,
  the one over the linear range, gives the sensitivity, LOD, LOQ, samples with their intervals, and the line you see; a sample that reads outside the range is marked
  *extrapolated*, and the line is dashed beyond the range. Standards to check are still found on all the standards, because a bad standard is often what
  shortens the range. *This changes the concentrations of samples in any study that has a saturating calibration.*
- **The automatic model choice no longer favours curves on a few points.** It compared models by AIC, which is biased towards extra parameters when there
  are only 5–8 standards, and it compared models fitted to different standards (the log-linear model leaves out a zero standard). It now uses AICc on
  the same standards, prefers the simpler model when two are within 2 of each other, and the model table shows Δ and the Akaike weight. On 200 simulated
  6-point straight-line calibrations it chose a curve 40 % of the time before and 8 % now. *This can change which model "Automatic" picks for an existing study.*

### Changed
- **Plots are colour-blind safe by default, and the interface is easier to read.** New installs start with the Okabe–Ito palette, now ordered so that neighbouring series stay
  at least 8 apart (OKLab ΔE × 100) under protan and deuteran simulation and 15 apart under normal vision (before: neighbours as close as 7.6, and the old blue / orange /
  green set had magenta and grey 1 apart for protan readers, which stays available as *Classic*; people who already chose a palette in Settings keep it). The colours that
  carry meaning in a plot (the peak window against an interferent, a step marker against a sample) are held to the same distance, and a test checks all of it. Secondary text
  (labels, hints, placeholders) now meets 4.5:1 contrast, the outline of buttons and inputs meets 3:1, and every control that takes keyboard focus shows it (before only text inputs did).
- **New app icon** (a dark tile with an "E" drawn from voltammogram curves) in the app, the Dock and window icon, the start page, About and reports, and the
  macOS, Windows and Linux packages. The Windows icon now has all its sizes (16–256 px).

### Removed
- The always-visible footer of the start page (the signature and the author's social icons). The signature stays in the About window, and the links in
  About, the Help menu and the toolbar's coffee button.

## [0.6.0] - 2026-11-14

Tools for the bench, for sensor design and for building prototypes: more instruments, checks on every file, calculators, electrode and wearable
analyses, prototype tracking with datasheets, and a command line.

### Added
- **More instruments.** Gamry `.DTA`, CH Instruments `.txt`, BioLogic EC-Lab `.mpt` and Autolab Nova exports are read next to PalmSens files:
  CV (one curve per cycle), LSV, DPV, SWV, chronoamperometry, open-circuit potential and impedance, in the app's units. A file is
  recognised by what it contains, so a `.txt` from one instrument is not mistaken for another's. **These four readers are preview:** they
  were written from the manufacturers' file descriptions and tested on synthetic files only.
- **Prototype tracking.** A **Devices** tab records each electrode's variant, lot, date and fabrication parameters (CSV in and out); acceptance rules (with a
  ferri/ferrocyanide template and named sets) give each electrode pass, fail or not measured and each variant or lot a yield with its 95 % Wilson interval. A
  **Redox couple** analysis of a CV sends ΔEp, the peak-current ratio, E½ and both peak currents to the study. A **Variants** tab compares variants (mean
  sensitivity with an interval from the spread between electrodes, pooled detection limit and range, reproducibility, retention, response time, yield) and plots
  a fabrication parameter against sensitivity or detection limit; **Export datasheet** writes one page per variant.
- **Command line and data package.** `report`, `workbook`, `datasheet`, `package`, `qc` and `convert` run without a window (exit code 1 when `qc` finds
  problems); *File ▸ Export data package…* writes a zip with the original files and checksums, every curve as CSV, the responses, devices, rules, settings and a
  README, readable without this program.
- **Wearable sensing.** Step responses report **t95** next to t90 (a level counts as reached on a 3-point running median, so one noisy sample is not
  mistaken for the response arriving); a *Steps against the first* setting treats jumps the other way as the sensor **recovering**, with their own
  times; a *Baseline drift* setting removes a straight-line drift fitted to the baseline. Responses can carry a **temperature** (T (°C) column), and a
  **Temperature** tab in the Study tab gives the coefficient in % per °C with its uncertainty, the response at a reference temperature and the RSD before
  and after compensating; the report has the same as a section.
- **Ion-selective electrodes.** *Ion-selective electrode (potentiometric)* in the Calibration panel finds the Nernstian region (leaving out the curved
  corner), reports the slope as a percentage of 2.303·RT/zF for the ion's charge and temperature, the IUPAC detection limit, the region's limits and E°
  (with Davies activity coefficients when a background ionic strength is given), and describes each unknown as below the limit, in the curved foot or above
  the region. Selectivity coefficients (separate-solution and fixed-interference) are available to scripts.
- **Response as the change from the blank.** A new *Response as* setting turns every response into the (percent) change from the mean blank of the same
  electrode, for label-free and signal-off sensors whose electrodes start from different baselines.
- **Calibration checks.** Samples read from a calibration get a 95 % confidence interval (exact for a straight line: the calibration line's crossing of the
  prediction band), and linear and log-linear calibrations test every standard for leverage, studentized residual and Cook's distance. Standards that sit
  far from the line or move it a lot are ringed on the plot, named in the warnings and listed in *Standards to check*; nothing is removed for you.
- **Bench calculators** (*Tools ▸ Bench calculators…*, `Ctrl/⌘ + Shift + B`): dilution, serial dilution, standard-addition pipette volumes (the exact
  inverse of the analysis's model, with warnings for volumes below a pipette's range and for a diluted matrix), the Randles–Sevcik peak current
  with the instrument current range to set, the Nernst slope with its temperature dependence, ionic strength with the Debye length, and weighing.
- **Import checks.** Every curve is looked over when it is loaded: points that are not numbers, time that runs backwards, a current stuck at the
  instrument's limit, isolated spikes (including PalmSens' wrong last point), a flat line, an open-circuit potential that has not settled, units that
  cannot be right, impossible impedance frequencies, and the same run loaded twice. A **Checks** column in *Measurements* shows the result (hover or
  select a curve for the details) and the report's Overview lists the findings. They are cautious and only ever say *look at this*.
- A file that has no reader but is a table of numbers (including `.xlsx`) opens the import dialog when dropped or opened, instead of being rejected.
- A CV file that does not state its scan rate gets one estimated from its time and potential columns, and says so.

### Changed
- Adding a folder lists only files an instrument reader recognises, so a stray `results.csv` or `notes.txt` is no longer reported as a load error.

## [0.5.2] - 2026-11-07

The update check works in the installed app.

### Fixed
- **The installed macOS app could not check for updates.** On a Mac without a python.org Python it failed with "A secure connection to GitHub could
  not be made (a certificate problem)", because the built app looked for its trusted certificates in a folder only the build machine has. The app now
  carries its own list of trusted certificates (certifi) and uses it as well as the system's; the build's self-test checks for it, so a build without
  the list fails. **Installed 0.5.1 apps cannot check for updates themselves: download 0.5.2 from the releases page once.**
- A failed update check says why (for example "unable to get local issuer certificate"), and the Release page button is available after a failure.

## [0.5.1] - 2026-11-06

A quieter start page, an About window with self-updating, and a new README.

### Added
- **Updates:** the About window has an **Updates** card (and *Help ▸ Check for updates…* starts it): it finds the newest GitHub release, shows
  its notes, downloads the installer for this system, verifies it against `SHA256SUMS.txt`, and installs it and reopens the app. Unsaved work is
  asked about first; if the install fails the old version is started again. Installed macOS apps, the Windows installer version and the
  Debian/Ubuntu package update themselves; the Windows portable zip and a run from source are pointed to the release page. A toolbar badge and a
  notice on the start page announce an update. The app looks once a day at startup (switch off in *Settings ▸ Files and storage*), contacts
  github.com only and sends nothing but its version.
- **About window** (*Help ▸ About*): a banner, version information (app, installation type, system, Python, PySide6, Qt, location) with a
  *Copy details* button, the author with links (website, GitHub, LinkedIn, Instagram), a support section and the methods text (folded away).
- **Buy me a coffee**: a button that is always in the toolbar. It opens a small card with the link, which also slides in once at startup.
  *Maybe later* closes it; *Don't show this at startup* (or *Settings ▸ Files and storage*) turns the startup card off; the button stays.
- **Signature:** *Made with 💙 by Wanghley Soares Martins* in the start-page footer and the About window.
- **File ▸ Open recent** is kept up to date, follows the *recent projects shown* setting and has a *Clear menu* entry.
- The package metadata names the author and carries the project, homepage and funding links.
- Documentation: a new README (screenshots, install, quick start) and `docs/` with the user guide, the analysis methods and the development guide.

### Changed
- **The start page is now minimal**: one centred column (name, version, update notice, three ways in with their shortcuts, a row of topics,
  help links) and a footer that stays in view. Recent projects moved to *File ▸ Open recent*.
- **The left panel is the project**: it is titled *Project* and shows the project's name, an unsaved marker, where it is saved and its files; the
  name and path moved there from the toolbar.
- Form controls (drop-downs, spin boxes, sliders, progress bars) now follow the theme, with crisp arrows; primary buttons have a gentle gradient
  and a disabled state; the toolbar separators are light lines instead of black ones.

### Fixed
- The folded-section headers (*Advanced…*) are left-aligned, as intended, instead of centred.
- The status bar says "1 file" and "1 CV run" instead of "1 files" and "1 CV runs".
- `SHA256SUMS.txt` is written with Unix line endings. The Windows runner's CRLF made `shasum -a 256 -c SHA256SUMS.txt` fail for the two Windows
  files of 0.5.0 on macOS and Linux (the files themselves were intact).
- The release workflow builds the Apple-silicon installer on `macos-15`: GitHub retired the `macos-14` runners on 2 November 2026, so the old
  label never started a job.

## [0.5.0] - 2026-11-04

A more rigorous standard-addition analysis, and the first installers for macOS, Windows and Debian/Ubuntu.

### Added
- **Installers** for macOS (`.dmg`, Apple silicon and Intel), Windows (installer and portable zip) and Debian/Ubuntu (`.deb`), built with
  PyInstaller by `packaging/build.py` and, on a version tag, by GitHub Actions, which publishes them as a GitHub Release with checksums.
  Every build smoke-tests the frozen program, and the `.deb` and the Windows installer are installed and run before they are released.
- `python -m echem_analyzer --selftest [FILE]`: analyses, reports, saves and draws every tab without a display, and writes the outcome as JSON.
- Double-clicking a `.echemproj` opens it in the app (macOS, Windows installer and Linux package register the file type); the app has a window icon.
- A CI workflow that runs the tests on every push and pull request.
- **Standard addition:** unit selectors for V₀, sample volume, volume per addition, verified (pipette-checked) volume and background current;
  C_x with a 95 % confidence interval and C_sample with its interval; the suitability check b·√Sxx/s(y); σ for LOD and LOQ from the residual
  s(y/x), the baseline noise or the SD of blank replicates (all three always shown); the result with and without the baseline point;
  warnings for a zero background, an impossible sample volume, a missing or double dilution correction, an implausible result, patterned
  residuals, a failed suitability check, a baseline-noise LOD far below the s(y/x) LOD, a point count that does not match the additions, and a
  settle time + window longer than a segment. All new settings are saved in presets and projects.
- `echem_analyzer.standard_addition.evaluate_points`: the same calculation for any (added concentration, signal) arrays, used by the CA analysis.

### Changed
- **Dilution is now one choice** (concentration, signal scaling or none) instead of two switches that could both be on and correct the dilution
  twice. Older projects and presets with both on keep the concentration correction.
- **LOD = 3.3σ/|b|** (was 3σ/|b|; the factor is adjustable) and the default σ is the residual s(y/x) (was the baseline noise). On data whose
  plateaus scatter more than the trace noise this gives a much larger, more honest LOD, and a warning says so.

### Known limits
- The installers are not signed: macOS Gatekeeper and Windows SmartScreen show a warning on first launch (the README explains how to
  continue). The macOS app is only ad-hoc signed and not notarized.
- The DPV, SWV, LSV, EIS, OCP and chronocoulometry readers still have only been checked on synthetic data, not on real instrument files.

## [0.4.0] - 2026-11-04

First tagged release: the platform for sensor electrochemistry beyond standard addition.

### Added
- **Techniques:** DPV, SWV, NPV, LSV, EIS, OCP, chronopotentiometry and chronocoulometry next to chronoamperometry and CV; technique
  recognition from the PalmSens method id or the title, with a manual override; import of any x–y table (*Import table…*).
- **Analyses:** baseline-corrected peaks, equivalent-circuit EIS fits (Randles with CPE and Warburg), step response and steady state,
  Cottrell and Anson.
- **Sensor study:** responses table, calibration (linear, log-linear, Michaelis–Menten, Hill; AIC), LOD, LOQ and linear range, reproducibility,
  stability, selectivity and spike recovery.
- **Electrode characterisation:** Randles–Sevcik electroactive area, scan-rate exponent, Laviron kinetics, double-layer capacitance.
- **Output:** PDF report and Excel workbook (native editable charts) that include the study; `.echemproj` projects with data, settings,
  responses and plots in one file.
- **Interface:** light and dark themes, Home and Close project, resizable panels that remember their sizes, a searchable in-app guide,
  a settings window (publication plot style, colour-blind-safe and greyscale palettes, export resolution, page size, defaults),
  `python -m echem_analyzer --version`.

### Known limits
- The DPV, SWV, LSV, EIS, OCP and chronocoulometry readers, the PalmSens method ids and the EIS layout inside `.pssession` were built from
  the file format and checked on synthetic data only; use the technique override or *Import table…* if a file is misread.
- Standard-addition numbers need your real cell volume, addition volumes and stock concentration (the defaults are placeholders).

## Earlier versions (before this repository)

- 0.3: plots embedded in projects, PDF and Excel export, redesigned light and dark interface.
- 0.2: multi-cycle CV analysis, saveable projects and named presets.
- 0.1: chronoamperometry standard addition with LOD and LOQ, and comparison of runs.

[Unreleased]: https://github.com/Wanghley/echem-analyzer/compare/v0.6.2...HEAD
[0.6.2]: https://github.com/Wanghley/echem-analyzer/releases/tag/v0.6.2
[0.6.1]: https://github.com/Wanghley/echem-analyzer/compare/v0.6.0...1ab0a11
[0.6.0]: https://github.com/Wanghley/echem-analyzer/releases/tag/v0.6.0
[0.5.2]: https://github.com/Wanghley/echem-analyzer/releases/tag/v0.5.2
[0.5.1]: https://github.com/Wanghley/echem-analyzer/releases/tag/v0.5.1
[0.5.0]: https://github.com/Wanghley/echem-analyzer/releases/tag/v0.5.0
[0.4.0]: https://github.com/Wanghley/echem-analyzer/releases/tag/v0.4.0
