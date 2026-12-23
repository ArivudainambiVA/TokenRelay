"""Application layer: the chat pipeline that composes capabilities through core ports.

Pipeline order: guardrails -> cache -> router -> resilience -> provider -> telemetry.
"""
