"""Animate every scene that has no clip yet, most important first. Safe to re-run: finished clips are skipped."""
import sys
from animate import ROOT, NEG, animate

S = "Cute 3D animated film, expressive character animation. "
TALK = NEG.replace(", talking", "")
JOBS = [
    ("png4", 3.5, S + "The evil orange cat narrows his eyes, slowly raises one eyebrow, speaks a short line with a sinister smirk, then grins wide. Lightning flashes across his face. Slow push in."),
    ("png6", 2.5, S + "The heroic golden dog bursts forward through the broken doors toward the camera, hair and shirt blowing in the wind, he shouts dramatically with his mouth wide open. Wood splinters fly, rain and lightning behind him."),
    ("png2", 3.0, S + "The chubby orange cat in the armchair slowly taps his paws together, tilts his head, speaks a short line with a smug smile, his big belly rising with a chuckle. Fireplace flickers. Slow push in."),
    ("png1", 2.5, S + "The sad white cat sobs, looks up with trembling lips and cries out a short line, her fluffy tail droops, tears roll down. Rain streams down the window."),
    ("png7", 4.5, S + "Awkward silence. The orange cat blinks slowly and turns his eyes to the dog, then speaks calmly. The dog blinks in confusion, his hair still blowing. The small white cat looks back and forth between them. Static camera, lightning flickers outside."),
    ("png8", 3.0, S + "The confused golden dog tilts his head, his ears and hair move in the wind, one eyebrow goes up, he hopefully asks a short question, then sniffs the air. Lightning outside. Static camera."),
    ("png3", 2.5, S + "Extreme close-up. The white cat's big blue eyes fill with tears, her lips tremble as she asks a short question, a tear rolls down her cheek, she blinks. Static camera."),
    ("png5", 2.8, "Cinematic product shot. Kibble pours from the automatic pet feeder into the bowl, golden light rays shimmer, glowing dust floats. Slow push in. The feeder stays solid and unchanged."),
]
JOBS.sort(key=lambda j: ['png1', 'png2', 'png3', 'png7', 'png8', 'png5', 'png4', 'png6'].index(j[0]))  # the opening shots matter most


def main():
    for scene, sec, prompt in JOBS:
        if list((ROOT / "clips").glob(f"{scene}_s*.mp4")):
            continue
        try:
            animate(scene, prompt, sec, 7, TALK)
        except Exception as e:
            print(f"STOP at {scene}: {type(e).__name__}: {str(e)[:400]}")
            sys.exit(1)
    print("all clips done")


if __name__ == "__main__":
    main()
