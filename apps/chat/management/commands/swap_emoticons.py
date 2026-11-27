"""Replace emoticon pictures with the bundled Noto Emoji set.

    python manage.py swap_emoticons            # show what would change
    python manage.py swap_emoticons --apply    # do it

Each emoticon whose code is known (see apps/chat/noto_codes.py) gets the
matching Noto picture. The new picture is also written over the old file,
so smileys inside old imported posts change too. The old files are
kept in media/emoticons-replaced/ first, so nothing is lost.

--add-missing also creates the default set (:) :( :D and so on) for codes the
forum doesn't have yet. On a new forum that gives you a ready-made picker.
"""
import shutil
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.chat.models import Emoticon
from apps.chat.noto_codes import ALL, DEFAULT

NOTO_DIR = Path(__file__).resolve().parents[2] / "emoticons" / "noto"
BACKUP_DIR = "emoticons-replaced"


def noto_for(code):
    return ALL.get(code) or ALL.get(code.lower())


class Command(BaseCommand):
    help = "Replace emoticon pictures with the bundled Noto Emoji set (free, Apache 2.0)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Make the changes (otherwise only list them).")
        parser.add_argument("--add-missing", action="store_true", help="Also add the default set for codes not present.")

    def handle(self, *args, apply=False, add_missing=False, **options):
        media = Path(settings.MEDIA_ROOT)
        swapped, unmatched = [], []
        for emo in Emoticon.objects.all():
            point = noto_for(emo.code)
            if not point:
                unmatched.append(emo)
                continue
            swapped.append(emo)
            if apply:
                source = NOTO_DIR / f"{point}.png"
                # Old posts embed the old file, so overwrite it (browsers show a
                # PNG fine even under a .gif name)...
                self.replace_file(media, emo.image.name, source)
                # ...and point the chatbox at a properly named copy.
                name = f"emoticons/noto/{point}.png"
                self.replace_file(media, name, source, backup=False)
                Emoticon.objects.filter(pk=emo.pk).update(image=name)

        added = []
        if add_missing:
            have = set(Emoticon.objects.values_list("code", flat=True))
            start = (Emoticon.objects.order_by("-position").values_list("position", flat=True).first() or 0) + 1
            for offset, (code, point) in enumerate(c for c in DEFAULT.items() if c[0] not in have):
                added.append(code)
                if apply:
                    name = f"emoticons/noto/{point}.png"
                    self.replace_file(media, name, NOTO_DIR / f"{point}.png", backup=False)
                    Emoticon.objects.create(code=code, image=name, position=start + offset)

        verb = "Replaced" if apply else "Would replace"
        self.stdout.write(f"{verb} {len(swapped)} emoticons: {' '.join(e.code for e in swapped)}")
        if add_missing:
            verb = "Added" if apply else "Would add"
            self.stdout.write(f"{verb} {len(added)} emoticons: {' '.join(added)}")
        if unmatched:
            self.stdout.write(
                f"{len(unmatched)} emoticons have no Noto match and were left as they are. "
                "Check them in the admin (Chat > Emoticons) and replace or delete any that came with IPB:"
            )
            for emo in unmatched:
                self.stdout.write(f"  {emo.code}  {emo.image.name}")
        if apply and swapped:
            self.stdout.write(f"The old pictures are kept in {media / BACKUP_DIR}.")
        if not apply:
            self.stdout.write("Nothing changed. Run again with --apply to make these changes.")

    def replace_file(self, media, name, source, backup=True):
        """Write source over media/name, keeping the first original (and its @2x twin) in the backup folder."""
        target = (media / name).resolve()
        if not target.is_relative_to(media.resolve()):
            return
        targets = [target] + sorted(target.parent.glob(f"{target.stem}@2x.*"))
        for path in targets:
            if backup and path.is_file():
                saved = media / BACKUP_DIR / path.relative_to(media.resolve())
                if not saved.exists():
                    saved.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, saved)
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, path)
