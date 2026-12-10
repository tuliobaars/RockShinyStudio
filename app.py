"""RockShiny Studio as a Shiny app:  shiny run app.py  (then open http://127.0.0.1:8000).
The same Studio opens from disk (index.html) or with python3 -m rockshiny_studio; RockShiny adds
it as one of its pages with rockshiny_studio.shiny."""
from rockshiny_studio.shiny import make_app

app = make_app()
