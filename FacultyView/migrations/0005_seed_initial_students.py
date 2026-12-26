from django.db import migrations


def seed_initial_students(apps, schema_editor):
    Branch = apps.get_model("FacultyView", "Branch")
    Section = apps.get_model("FacultyView", "Section")
    Year = apps.get_model("FacultyView", "Year")
    Student = apps.get_model("FacultyView", "Student")

    cse, _ = Branch.objects.get_or_create(branch="CSE")
    ds, _ = Branch.objects.get_or_create(branch="DS")
    section_a, _ = Section.objects.get_or_create(section="A")
    section_b, _ = Section.objects.get_or_create(section="B")
    years = {}
    for value in range(1, 5):
        years[value], _ = Year.objects.get_or_create(year=value)

    students = [
        ("2100300100111", "Mohd Aqib", "Farooqi", cse, section_b, years[3]),
        ("2100300100119", "Shantanu", "Pant", ds, section_a, years[4]),
        ("2100300100117", "Amit", "Kunwar", cse, section_a, years[2]),
        ("2100300100110", "Mohd", "Azeem", cse, section_b, years[3]),
        ("2100300100120", "Dheeraj", "Jha", ds, section_b, years[1]),
    ]
    for roll, first_name, last_name, branch, section, year in students:
        Student.objects.get_or_create(
            s_roll=roll,
            defaults={
                "s_fname": first_name,
                "s_lname": last_name,
                "s_branch": branch,
                "s_section": section,
                "s_year": year,
            },
        )


def remove_seeded_students(apps, schema_editor):
    Student = apps.get_model("FacultyView", "Student")
    Student.objects.filter(
        s_roll__in=[
            "2100300100111",
            "2100300100119",
            "2100300100117",
            "2100300100110",
            "2100300100120",
        ]
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("FacultyView", "0004_branch_section_year_alter_student_s_branch_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_initial_students, remove_seeded_students),
    ]
