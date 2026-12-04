"""A model listing is not proof that inference startup has finished."""
def inference_ready(payload, expected_model):
    return (isinstance(payload, dict) and payload.get('model_ready') is True
            and payload.get('preload_in_progress') is False
            and not payload.get('preload_failures')
            and payload.get('loaded_model') == expected_model)
