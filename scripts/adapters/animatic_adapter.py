from .base import AdapterCapabilities,BaseAdapter,ShotResult
from animatic import render


class AnimaticAdapter(BaseAdapter):
    def capabilities(self):
        return AdapterCapabilities('animatic','animatic',True,False,False,600,('16:9','9:16'))

    def estimate_cost(self,req):
        return 0.0

    def _render(self,req,path):
        w,h=(360,640) if req.aspect_ratio=='9:16' else (640,360)
        shot=dict(shot_id=req.shot_id,duration_s=req.duration_s,shot_type='preview',
                  camera_move='locked',screen_direction='static',dialogue=req.dialogue)
        meta=render([shot],path,width=w,height=h)
        return ShotResult(True,req.shot_id,'animatic',output_path=path.relative_to(self.base),
                          actual_duration_s=meta['duration_s'],resolution=meta['resolution'],
                          degraded=meta['degraded'],cost_usd=0.0,provenance=meta)
