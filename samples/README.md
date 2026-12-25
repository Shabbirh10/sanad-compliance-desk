# Demo corpus

Fictional policy documents (English, Arabic and mixed language) for Sanad demos. Nour Financial Group is not a real company; all names, figures and contact details are made up.

```bash
make seed         # load the corpus and run example reviews
make seed-reset   # same, after clearing the local database
make samples      # regenerate the files
```

To seed a running API instead:

```bash
PYTHONPATH=backend .venv/bin/python scripts/seed_demo.py --api --base-url http://localhost:8000
```

For demos only. Not legal advice.
