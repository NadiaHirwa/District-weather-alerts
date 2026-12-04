"""Lets you run the project with: python -m district_weather"""

from .pipeline import main

raise SystemExit(main())   # exit code 0 = success, 1 = failure
