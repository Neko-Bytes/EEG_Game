"""Shock events. One file per event type, each registered by name.

To add an event:
1. create events/<name>.py with a ShockEvent subclass decorated with @register("<name>")
   and a frozen Params dataclass;
2. add its numbers under <name>: in config/events.yaml;
3. import the module in events/catalog.py (added with the first real event).
"""
