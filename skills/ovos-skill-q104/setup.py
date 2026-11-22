from setuptools import setup

SKILL_ID = "ovos-skill-q104.mahdsip"

setup(
    name="ovos-skill-q104",
    version="0.1.0",
    description="OVOS Common Play skill to play Q104 Kansas City through the household Tvheadend",
    packages=["ovos_skill_q104"],
    package_data={"ovos_skill_q104": ["res/*"]},
    include_package_data=True,
    install_requires=["ovos-workshop>=7.0.0", "ovos-utils>=0.1.0"],
    entry_points={"opm.skill": f"{SKILL_ID}=ovos_skill_q104:Q104Skill"},
)
