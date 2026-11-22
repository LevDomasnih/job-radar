"""Reviewed OpenRouter model choices; prices are USD/MTok routing ceilings."""
OPENROUTER_MODELS = {
    "openai/gpt-6-luna": ("GPT-6 Luna", .20, .75),
    "deepseek/deepseek-v4-flash-0731": ("DeepSeek V4 Flash 0731", .14, .50),
    "z-ai/glm-5.3-flash": ("GLM 5.3 Flash", .15, .50),
    "qwen/qwen3.8-flash": ("Qwen3.8 Flash", .20, .60),
}
OPENROUTER_JEV_MODELS = ("typesafe/jev-1.14", "typesafe/jev-1.13")
# Search generation has its own reviewed route, independent of vacancy review.
OPENROUTER_SEARCH_MODELS = {
    "openai/gpt-6-luna": OPENROUTER_MODELS["openai/gpt-6-luna"],
    "openai/gpt-6.2-sol": ("GPT-6.2 Sol", 2.0, 10.0),
}
# Preserve saved configurations, but do not offer a route that failed the live
# schema pilot for new UI selections. Revalidate before making it selectable.
UNAVAILABLE_TEXT_MODELS = {"z-ai/glm-5.3-flash"}


STRICT_UNSUPPORTED_KEYS = frozenset({
    'default', 'title', 'pattern', 'minLength', 'maxLength',
    'minItems', 'maxItems', 'minimum', 'maximum',
})


def strict_schema(schema):
    """Make Pydantic JSON schemas strictly portable across OpenRouter providers."""
    if isinstance(schema, list):
        return [strict_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    result = {}
    for key, value in schema.items():
        if key in STRICT_UNSUPPORTED_KEYS:
            continue
        if key in {'properties', '$defs'} and isinstance(value, dict):
            result[key] = {name: strict_schema(sub) for name, sub in value.items()}
        else:
            result[key] = strict_schema(value)
    if result.get("type") == "object":
        result["additionalProperties"] = False
        result["required"] = list(result.get("properties", {}))
    return result
