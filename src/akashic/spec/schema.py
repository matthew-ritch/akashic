"""JSON schema for LLM spec output validation."""

IMPLICIT_SPEC_SCHEMA = {
    "type": "object",
    "properties": {
        "product_identity": {
            "type": "object",
            "properties": {
                "jtbd": {"type": "string"},
                "description": {"type": "string"},
                "anti_goals": {"type": "array", "items": {"type": "string"}},
                "flags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["jtbd", "description"],
        },
        "target_user": {
            "type": "object",
            "properties": {
                "role": {"type": "string"},
                "work_context": {"type": "string"},
                "tech_level": {"type": "string"},
                "domain": {"type": "string"},
                "reading_level": {"type": "string"},
                "terms_recognized": {"type": "array", "items": {"type": "string"}},
                "terms_present": {"type": "array", "items": {"type": "string"}},
                "flags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["role", "tech_level"],
        },
        "value_hierarchy": {
            "type": "object",
            "properties": {
                "value_prop": {"type": "string"},
                "per_page": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "page": {"type": "string"},
                            "primary_element": {"type": "string"},
                            "user_action": {"type": "string"},
                        },
                    },
                },
                "feature_stack": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "feature": {"type": "string"},
                            "prominence": {"type": "string"},
                            "clicks_from_home": {"type": "integer"},
                            "kano": {"type": "string"},
                        },
                    },
                },
                "color_semantics": {"type": "object"},
                "flags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["value_prop"],
        },
        "workflows": {
            "type": "object",
            "properties": {
                "journeys": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "steps": {"type": "array", "items": {"type": "string"}},
                            "success_state": {"type": "string"},
                        },
                    },
                },
                "cog_walkthrough": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "step": {"type": "string"},
                            "will_try": {"type": "string"},
                            "will_notice": {"type": "string"},
                            "will_connect": {"type": "string"},
                            "will_see_progress": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                    },
                },
                "friction_map": {"type": "object"},
                "flags": {"type": "array", "items": {"type": "string"}},
            },
        },
        "onboarding": {
            "type": "object",
            "properties": {
                "first_minute": {"type": "string"},
                "time_to_value": {"type": "string"},
                "time_to_value_clicks": {"type": "integer"},
                "assessment": {"type": "string"},
                "flags": {"type": "array", "items": {"type": "string"}},
            },
        },
        "emotional_register": {
            "type": "object",
            "properties": {
                "primary_emotion": {"type": "string"},
                "feels_like": {"type": "string"},
                "does_not_feel_like": {"type": "string"},
                "flags": {"type": "array", "items": {"type": "string"}},
            },
        },
        "sources": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "detail": {"type": "string"},
                    "url": {"type": "string"},
                },
                "required": ["detail"],
            },
        },
    },
    "required": [
        "product_identity",
        "target_user",
        "value_hierarchy",
        "workflows",
        "onboarding",
        "emotional_register",
        "sources",
    ],
}
