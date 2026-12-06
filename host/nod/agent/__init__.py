"""The agent that drives the airlock: nod agent run --sim "take a good UV image of the gel, nothing saturated".

  loop.py      snapshot, pick a tier, one command through the airlock, until the task's checks pass
  router.py    small model by default; the large one when the small is unsure, a command fails twice,
               or the screen doesn't match the profile
  checks.py    what "done" means for a task (--check, or the instrument's task words)
  models.py    Claude through the Anthropic SDK (key only from ANTHROPIC_API_KEY), or a FakeModel
  usage.py     the monthly allowance in ~/.nod/usage.json; pauses and asks when it runs out
  agent.toml   model IDs, effort, units per step, allowance, step limit (override in ~/.nod/agent.toml)

The agent never touches the instrument itself. Every command goes to the airlock service, so the
instrument rules and the taps on the Nod key apply exactly as they do to a person.
"""
