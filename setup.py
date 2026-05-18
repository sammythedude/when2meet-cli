from setuptools import setup


setup(
    name="when2meet-cli",
    version="0.1.0",
    description="CLI for When2meet participant login and availability automation.",
    py_modules=["when2meet_cli"],
    python_requires=">=3.9",
    entry_points={
        "console_scripts": [
            "when2meet-cli=when2meet_cli:main",
        ],
    },
)
