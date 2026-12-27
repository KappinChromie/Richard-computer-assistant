"""Richard himself: his voice, speaking speed, and the desktop pet."""
import asyncio
import os
from typing import Annotated, Literal

from richard.paths import IS_WINDOWS
from richard.tools import app, tool

BUDDY = IS_WINDOWS or bool(os.environ.get("DISPLAY"))   # Linux: the buddy needs X11 or XWayland


@tool
def list_voices(accent: Annotated[str, "Locale filter, e.g. 'en-GB', 'en-US', 'en-AU', or 'en' for all English"] = "en",
                gender: Annotated[str, "'Male', 'Female' or '' for both"] = "") -> str:
    """List available voices Richard could switch to."""
    import edge_tts
    vs = [v for v in asyncio.run(edge_tts.list_voices())
          if v["Locale"].lower().startswith(accent.lower()) and (not gender or v["Gender"].lower() == gender.lower())]
    return ", ".join(f"{v['ShortName']} ({v['Gender']})" for v in vs[:40]) or "No voices match."


@tool
def change_voice(voice: Annotated[str, "Exact voice name from list_voices, e.g. 'en-US-GuyNeural'"]) -> str:
    """Change Richard's speaking voice (call list_voices first to pick one)."""
    import edge_tts
    names = {v["ShortName"].lower(): v["ShortName"] for v in asyncio.run(edge_tts.list_voices())}
    real = names.get(voice.lower())
    if not real:
        return f"No voice called {voice}. Use list_voices to see options."
    app.tts.voice = real
    app.tts.save_settings()
    return f"Voice changed to {real}."


@tool
def change_speaking_speed(percent: Annotated[int, "Speed change from normal: -50 (slower) to +100 (faster), 0 = normal"]) -> str:
    """Make Richard talk faster or slower."""
    app.tts.rate = max(-50, min(100, percent))
    app.tts.save_settings()
    return f"Speaking speed set to {app.tts.rate:+d} percent."


@tool(when=BUDDY)
def show_yourself() -> str:
    """Show Richard's little desktop character, who walks around following the mouse."""
    if app.pet is None:
        return "The desktop character isn't available right now."
    app.pet.show()
    return "Your desktop character (that's you, Richard) is now on screen, waving. Reply in first person."


@tool(when=BUDDY)
def do_a_trick(trick: Literal["flip", "jump", "spin", "dance", "wave", "bow"]) -> str:
    """Make Richard's desktop character do a trick (shows him first if he's hidden)."""
    if app.pet is None:
        return "The desktop character isn't available right now."
    app.pet.trick(trick)
    return f"Your desktop character (that's you, Richard) is doing a {trick} now. Reply in first person, e.g. 'Watch this!'"


def _pet_ready() -> str | None:
    if app.pet is None or not hasattr(app.pet, "do"):
        return "The desktop character isn't available right now."
    return None


@tool(when=BUDDY)
def set_buddy_mode(mode: Literal["follow", "parkour", "chill"]) -> str:
    """Change what Richard's desktop character does: 'follow' the mouse ("follow me"),
    'parkour' around windows, icons and things inside apps ("parkour"), or 'chill' -
    hang out in one spot and eventually nap in a little bed ("chill out")."""
    if err := _pet_ready():
        return err
    app.pet.do("set_mode", mode)
    return {"follow": "Your character (you, Richard) is now following the mouse.",
            "parkour": "Your character (you, Richard) is now doing parkour around the screen.",
            "chill": "Your character (you, Richard) is now chilling out, and will nap in a bed after a while."}[mode] \
        + " Reply in first person."


@tool(when=BUDDY)
def equip_item(item: Literal["rocket_boots", "roller_skates", "spring_shoes", "pogo_stick",
                             "spike_claws", "grappling_hook", "umbrella", "jetpack"]) -> str:
    """Give Richard's desktop character an item. Feet (one at a time): rocket_boots (huge jumps),
    roller_skates (fast, skids, glides), spring_shoes (bouncy landings), pogo_stick (always bouncing).
    Hands (one at a time): spike_claws (climb walls), grappling_hook (swing to far ledges),
    umbrella (float down slowly). Back: jetpack (fly in bursts, lands to refuel)."""
    if err := _pet_ready():
        return err
    from richard.parkour import SLOTS
    info = app.pet.info() if hasattr(app.pet, "info") else {}
    swapped = [i for i in info.get("items", []) if SLOTS.get(i) == SLOTS[item] and i != item]
    app.pet.do("equip", item)
    note = f" (that replaced the {swapped[0].replace('_', ' ')}, same slot)" if swapped else ""
    return f"Your character (you, Richard) now has {item.replace('_', ' ')} on{note}. Reply in first person."


@tool(when=BUDDY)
def unequip_item(item: Literal["rocket_boots", "roller_skates", "spring_shoes", "pogo_stick", "spike_claws",
                               "grappling_hook", "umbrella", "jetpack", "everything"]) -> str:
    """Take an item off Richard's desktop character (or everything)."""
    if err := _pet_ready():
        return err
    app.pet.do("unequip", item)
    return f"Took off {'all items' if item == 'everything' else item.replace('_', ' ')}. Reply in first person."


@tool(when=BUDDY)
def start_buddy_game(game: Literal["parkour_challenge", "hide_and_seek", "tag", "catch", "obstacle_course",
                                    "whack_a_richard", "treasure_hunt"]) -> str:
    """Start a game with Richard's desktop character: parkour_challenge (drag 3 flags, he collects
    them timed), hide_and_seek (he hides in a desktop file), tag (he chases the cursor), catch (drag
    him to catch falling goodies), obstacle_course (user draws platforms, he runs it), whack_a_richard
    (click him when he pops up), treasure_hunt (warmer/colder hints to a hidden coin)."""
    if err := _pet_ready():
        return err
    if game == "hide_and_seek":
        from richard import world
        if IS_WINDOWS and not world.desktop_icons(0):     # Linux: he hides behind a window
            return "There are no files on the desktop to hide in, so hide and seek can't start."
    app.pet.do("start_game", game)
    tips = {"tag": "Tag started: after a 3-second countdown you (Richard) chase their mouse cursor; they keep it away as long as they can.",
            "catch": "Catch started: goodies fall from the top for 60 seconds; they drag you (Richard, holding a basket) to catch them.",
            "obstacle_course": "Obstacle course started: they drag to draw platforms and walls on screen, then press Ready and you run it.",
            "whack_a_richard": "Whack-a-Richard started: you pop up from behind windows and icons; they click you before you duck back down. 40 seconds.",
            "treasure_hunt": "Treasure hunt started: a coin is hidden on screen; you tell them warmer or colder as they move the mouse; they click to dig. Their clicks won't reach their apps until it's found or they say they're done."}
    if game in tips:
        return tips[game] + " Reply briefly and playfully in first person."
    if game == "parkour_challenge":
        return ("Parkour challenge started: three flags and a Ready button are on screen. Tell the user to drag "
                "the flags wherever they like and press Ready. Reply briefly in first person.")
    return ("Hide and seek started: you (Richard) are hiding in one of their desktop files; they find you by "
            "opening it. Reply briefly and playfully, don't reveal which file.")


@tool(when=BUDDY)
def stop_buddy_game() -> str:
    """Stop the current desktop-character game ("I'm done playing") and go back to the
    previous mode (following the mouse, parkour or chilling)."""
    if err := _pet_ready():
        return err
    info = app.pet.info() if hasattr(app.pet, "info") else {}
    if info and not info.get("game"):
        return "No game is running."
    app.pet.do("stop_game")
    return "Game stopped, back to what you were doing before. Reply briefly in first person."


@tool(when=BUDDY)
def hide_yourself() -> str:
    """Hide Richard's desktop character."""
    if app.pet is None:
        return "The desktop character isn't available right now."
    app.pet.hide()
    return "Your desktop character (that's you, Richard) is hidden now. Reply in first person."
