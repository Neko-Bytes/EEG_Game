"""Everything that talks to CARLA. The only package allowed to import carla.

carla is imported inside functions, so this package can be imported (and its
pure helpers tested) on machines without CARLA installed.
"""
