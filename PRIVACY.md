
# Privacy and Data Sanitization

## Privacy by Design

Task Tracker operates locally using Python, Tkinter, and SQLite.

- No browser automation or monitoring.
- No external API connections during application use.
- No preloaded employer names or private task identifiers.
- No personal databases or actual QA records included.
- User data is stored separately from the application source code.
- Automated tests use synthetic data.

## Verification Results

Version 0.4 was reviewed on December 26, 2026.

| Verification | Result |
|---|---|
| Original private identifier scan | Passed |
| Employer-specific reference scan | Passed |
| Source file integrity comparison | 7 of 7 matched |
| Empty database initialization | Passed |
| Synthetic test data verification | Passed |
| Automated unit tests | 15 of 15 passed |
| Git ignore safeguards | Present |

## Data Protection

Personal task records, screenshots, databases, and exports should never be committed to this repository.

The application includes a `.gitignore` file to help prevent accidental inclusion of local data and generated files.

## Limitations

This verification applies to the reviewed Version 0.4 source files. It does not constitute independent privacy certification or verification of the entire Git repository history.

Users are responsible for protecting their locally stored data and complying with applicable confidentiality requirements.
