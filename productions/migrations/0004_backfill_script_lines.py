from django.db import migrations


def backfill(apps, schema_editor):
    Scene = apps.get_model("productions", "Scene")
    ScriptLine = apps.get_model("productions", "ScriptLine")
    alias = schema_editor.connection.alias
    for scene in Scene.objects.using(alias).iterator():
        ScriptLine.objects.using(alias).bulk_create([
            ScriptLine(scene_id=scene.pk, number=i, text=text)
            for i, text in enumerate(scene.text.splitlines(), 1)
        ])


class Migration(migrations.Migration):
    dependencies = [("productions", "0003_scriptline_cue_scriptline_unique_script_line_and_more")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
