import sys
import threading

from django.test import SimpleTestCase

from playbill.pdf import Person, Playbill, build

from .helpers import jpeg


def playbill(tag, shade):
    photo = jpeg(600, 600, (shade, 100, 100))
    return Playbill(
        title=f"Lorem {tag}", venue=f"Venue {tag}", note=f"Note {tag} lorem ipsum dolor. " * 40,
        directors=(Person(f"Director {tag}", "Director", f"Bio {tag} " * 20, photo),),
        cast=tuple((f"Character {tag}{i}", f"Actor {tag}{i}") for i in range(8)),
        company=tuple(Person(f"Actor {tag}{i}", f"Character {tag}{i}", f"Bio {tag} " * (5 + 7 * i), photo if i % 2 else None)
                      for i in range(10)),
    )


class ThreadTests(SimpleTestCase):
    def test_builds_on_four_threads_at_once_all_succeed_and_match_one_thread(self):
        playbills = {tag: playbill(tag, 40 * i) for i, tag in enumerate("ABCD")}
        expected = {tag: build(bill) for tag, bill in playbills.items()}
        results, errors = {tag: [] for tag in playbills}, []

        def work(tag):
            for _ in range(10):
                try:
                    results[tag].append(build(playbills[tag]))
                except Exception as error:
                    errors.append(repr(error))

        threads = [threading.Thread(target=work, args=(tag,)) for tag in playbills]
        # Switching threads very often makes a clash between builds likely within a short run.
        interval = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)
        try:
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        finally:
            sys.setswitchinterval(interval)
        self.assertEqual(errors, [])
        for tag, outputs in results.items():
            self.assertEqual(len(outputs), 10)
            self.assertTrue(all(output == expected[tag] for output in outputs), tag)
