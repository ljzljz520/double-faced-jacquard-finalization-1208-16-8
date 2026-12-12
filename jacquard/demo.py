from .samples import generate_sample_set
from .console import InspectionConsole
from .viewer import ConsoleViewer
from .interleave import interleave_schedule
import random


def main():
    specs = generate_sample_set(24)
    spec = specs[0]
    console = InspectionConsole()
    viewer = ConsoleViewer(console)
    rng = random.Random(11)
    schedule = interleave_schedule(
        spec.front_stream, spec.back_stream, spec.seal_order, rng)

    stop = len(schedule)
    for index, (side, chunk) in enumerate(schedule):
        console.feed(side, chunk)
        if side == "front" and console.is_sealed("front"):
            print("front sealed; flip to back ->", viewer.flip())
            print(viewer.view().status_line())
            print("flip back ->", viewer.flip())
            stop = index + 1
            break

    for side, chunk in schedule[stop:]:
        console.feed(side, chunk)
    print("\n".join(viewer.progress_lines()))
    print("seal order:", [e.side for e in console.seal_events()])


if __name__ == "__main__":
    main()
