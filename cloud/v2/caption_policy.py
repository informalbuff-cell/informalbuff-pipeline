"""Original concise edition copy; never include article-body paragraphs."""
SCENE_COPY={"map_weather":"Weather risks","map_tanker":"Maritime developments","map_geo":"Regional developments","trade_chip":"Technology and trade","space":"Space science update","science":"Science developments","phone":"Device security update","data_breach":"Data security update","parliament":"Policy and government","finance":"Economic developments","screen":"Technology developments","protest":"Public reaction","documents":"Document and legal developments","crypto":"Digital finance developments","culture":"Culture developments","console":"Gaming developments"}
def cover_tagline(item: dict) -> str:
    validated=item.get("cover_hook")
    if item.get("cover_hook_verified") is True and isinstance(validated,str) and 4<=len(validated.split())<=9 and len(validated)<=82:
        return validated
    scene=item.get("visual_scene") or "generic"
    topic=SCENE_COPY.get(scene)
    if not topic:
        category=str(item.get("category") or "NEWS").lower()
        topic={"health":"Health developments","business":"Business developments","world":"World developments","tech":"Technology developments","science":"Science developments","politics":"Public affairs","civic":"Community developments"}.get(category,"Today's lead stories")
    countries=item.get("map_countries") or []
    if countries and scene in {"map_weather","map_geo","map_tanker","trade_chip"}:
        topic += " in "+str(countries[0])
    return topic+" • In focus"
