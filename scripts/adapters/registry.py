from .animatic_adapter import AnimaticAdapter
from .blender_adapter import BlenderAdapter
from .comfyui_adapter import ComfyUIAdapter
from .hyperframes_adapter import HyperFramesAdapter

BUILTIN_OFFLINE_ADAPTERS = ('animatic',)
LOCAL_ENGINE_ADAPTERS = ('comfyui', 'blender', 'hyperframes')


def list_adapters():
    """Return always-available zero-external-engine built-in adapters."""
    return BUILTIN_OFFLINE_ADAPTERS


def list_all_adapters():
    """Return built-in plus zero-MCP local video engine adapters."""
    return BUILTIN_OFFLINE_ADAPTERS + LOCAL_ENGINE_ADAPTERS


def get_adapter(name, **kwargs):
    if name == 'animatic':
        return AnimaticAdapter(**kwargs)
    if name == 'comfyui':
        return ComfyUIAdapter(**kwargs)
    if name == 'blender':
        return BlenderAdapter(**kwargs)
    if name == 'hyperframes':
        return HyperFramesAdapter(**kwargs)
    raise ValueError('unknown built-in adapter')
