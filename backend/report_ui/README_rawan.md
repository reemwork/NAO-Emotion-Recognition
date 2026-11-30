# NAO Emotion Lab — Interactive Report

## Preview

Open `index.html` in a modern browser. The page contains no invented session data. Until Python passes in a real session, metrics show unavailable values and the history and gallery remain empty.

## Connect your Python report

1. Copy `report_template.py`, `index.html`, `style.css`, `script.js`, and the `assets/` folder into your project (keep them together).
2. In the Python module that contains the current HTML report function, import the adapter:

   ```python
   from report_template import render_report
   ```

3. At the point where the existing Python function returns its HTML, add this call (this is the integration point):

   ```python
   return render_report(report, facial)
   ```

   The adapter reads `report["first_attempt_performance"]["accuracy_excluding_unclear"]`, `report["attempt_history"]`, and `facial["frames"]`, matching the provided Python snippet. It optionally displays session metadata from `report["session_metadata"]` or `report["session"]`. Missing fields safely appear as unavailable or empty.

4. Save the returned HTML beside `style.css`, `script.js`, and `assets/nao-robot.svg`. Or write the full folder directly:

   ```python
   from report_template import write_report
   write_report(report, facial, "session-report")
   ```

   Then open `session-report/index.html`. Keep those files together when sharing the report.

## Included interactions

- Search and evaluation filters for verbal attempts
- Summary metrics and verbal-label distribution
- Camera-frame gallery with category filtering and image enlargement
- Print / Save as PDF control
- Responsive layout, keyboard-accessible image preview, and reduced-motion support

The page does not include sample session results. Facial expressions are described as model observations and are not presented as engagement, emotional certainty, or clinical assessment.
