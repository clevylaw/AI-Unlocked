# AI for Legal Work

A free course on AI for legal work, in plain English. The site was called AI Unlocked until November 2026, and its address is unchanged: https://clevylaw.github.io/AI-Unlocked/

## How the site is made

Every page is generated. Edit the files in `src/`, then run the build.

| What | Where |
|---|---|
| Lesson text, Try-it prompt, quiz, extra scenario questions (`scenarios`), "Doing it safely" checklist (`checklist`), technical note, sources | `src/lessons/<module>-<lesson>.html` (JSON at the top, lesson body below). Lessons on duties, everyday work and practice areas use the headings The task, The rules and How it goes wrong. |
| Module names, recaps, paths, questions, glossary | `src/course.json` |
| Page template and all page text outside lessons | `build.py` |
| Look and layout | `assets/site.css` |
| Progress, paths, quizzes, read-aloud, certificates | `assets/app.js` |
| AI tools and AI models lists, plus the AI models page's "What today's models can do" and quarterly "What changed" notes | `catalog.json`, updated every Monday by a cloud routine that follows `docs/weekly-update.md` and checks its work with `scripts/check_catalog.py` |
| Monthly check of the laws, rules and cases the lessons rely on | A cloud routine that follows `docs/law-check.md` and writes its findings to `docs/law-check-report.md`. It never changes lessons. |
| Recorded read-aloud audio | `audio/` (made by `make_audio.py`) |
| Practice lab exercises (spot the fake citation, Can I use AI for this?) | `src/practice.json` (content) and `assets/practice.js` (how they work) |
| How this course was checked page | `src/how-verified.html` |
| AI studio (module 8): lessons `src/lessons/8-*.html` with a `log` field for the studio log; the made-up matter file | `src/matter-file.html`. |
| What changed page | `src/changes.json`. Add an entry whenever a lesson changes because the law, a rule or a case changed. |

```bash
python3 build.py
```

Then check everything: the lessons, the tools list and every link between pages.

```bash
python3 scripts/check_site.py
```

After changing lesson text, record the changed parts again. Only blocks whose words changed are recorded. The Speechify API key is read from `SPEECHIFY_API_KEY` or `~/.config/ai-unlocked/speechify_api_key`, never from this repository.

```bash
python3 make_audio.py
```

Saved progress uses the same browser storage keys as the first version of the site, so learners keep their progress.
