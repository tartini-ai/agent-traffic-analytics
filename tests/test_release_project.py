"""tools/releasing/project.py: the version comes from agentcake/__init__.py alone, the metadata from
pyproject.toml, and the package is every file of agentcake/ except what is never shipped.

    python3 -I -m unittest discover -s tests -v      (from the repository root)
"""
import os
import re
import string
import unittest

import release_platforms  # noqa: F401  (on Windows it skips this module: no release is built there)
from release_trees import ROOT, VERSION, edit_pyproject, make_tree, settings, write
from test_install_docs import README_MD, release_tag, repositories

import agentcake  # noqa: E402  (release_trees puts the repository on sys.path)
from tools.releasing.project import Project
from tools.releasing.settings import ReleaseError

NO_DEPENDENCIES = "dependencies = []"
# protocol: the labels PyPA's "Well-known Project URLs in Metadata" names, normalized as it says
WELL_KNOWN_LABELS = ("homepage", "source", "download", "changelog", "releasenotes", "documentation", "issues", "funding")


class Version(unittest.TestCase):
    def test_the_version_is_read_from_the_package(self):
        self.assertEqual(Project(make_tree(self), settings()).version, VERSION)

    def test_the_repository_version_is_agentcake_init(self):
        self.assertEqual(Project(ROOT, settings()).version, agentcake.__version__)

    def test_a_version_in_pyproject_stops_the_release(self):
        tree = make_tree(self)
        write(tree, "pyproject.toml", '[project]\nname = "agentcake"\nversion = "9.9.9"\ndynamic = ["description"]\n')
        with self.assertRaises(ReleaseError):
            Project(tree, settings())

    def test_no_version_in_the_package_stops_the_release(self):
        tree = make_tree(self, {"agentcake/__init__.py": '"""No version here."""\n'})
        with self.assertRaisesRegex(ReleaseError, "__version__"):
            Project(tree, settings())


class Metadata(unittest.TestCase):
    def test_fields_come_from_pyproject_and_the_docstring(self):
        text = Project(make_tree(self), settings()).metadata()
        head, body = text.split("\n\n", 1)
        self.assertEqual(head.splitlines(), [
            "Metadata-Version: 2.2", "Name: agentcake", f"Version: {VERSION}",
            "Summary: A made-up AgentCake for the release tests.", "Requires-Python: >=3.11",
            "Description-Content-Type: text/markdown"])
        self.assertEqual(body, "# A made-up AgentCake\n\nFor the release tests.\n")

    def test_a_license_expression_and_file_need_metadata_2_4(self):
        tree = make_tree(self, {"LICENSE": "made-up licence text\n"})
        edit_pyproject(tree, NO_DEPENDENCIES, NO_DEPENDENCIES + '\nlicense = "MIT"')
        lines = Project(tree, settings()).metadata().splitlines()
        self.assertIn("Metadata-Version: 2.4", lines)
        self.assertIn("License-Expression: MIT", lines)
        self.assertIn("License-File: LICENSE", lines)

    def test_a_license_file_alone_is_listed(self):
        project = Project(make_tree(self, {"LICENSE": "made-up licence text\n"}), settings())
        self.assertEqual(project.license_files(), ["LICENSE"])
        self.assertIn("License-File: LICENSE", project.metadata().splitlines())

    def test_no_license_file_yet_is_fine(self):
        self.assertEqual(Project(make_tree(self), settings()).license_files(), [])

    def test_a_license_files_pattern_that_matches_nothing_stops_the_release(self):
        tree = make_tree(self)
        edit_pyproject(tree, NO_DEPENDENCIES, NO_DEPENDENCIES + '\nlicense-files = ["COPYING"]')
        with self.assertRaisesRegex(ReleaseError, "COPYING"):
            Project(tree, settings()).metadata()

    def test_dependencies_stop_the_release(self):
        tree = make_tree(self)
        edit_pyproject(tree, NO_DEPENDENCIES, 'dependencies = ["requests"]')
        with self.assertRaisesRegex(ReleaseError, "dependencies"):
            Project(tree, settings())

    def test_a_project_key_the_release_does_not_write_stops_it(self):
        tree = make_tree(self)
        edit_pyproject(tree, NO_DEPENDENCIES,
                       NO_DEPENDENCIES + '\ngui-scripts = {agentcake-gui = "agentcake.cli:main"}')
        with self.assertRaisesRegex(ReleaseError, "gui-scripts"):
            Project(tree, settings())

    def test_keywords_and_classifiers_become_metadata_fields_in_their_order(self):
        # core metadata: Keywords is one field, its words separated by commas; Classifier, one field each
        tree = make_tree(self)
        edit_pyproject(tree, NO_DEPENDENCIES, NO_DEPENDENCIES + '\nkeywords = ["AI agents", "session replay"]\n'
                       'classifiers = ["Development Status :: 4 - Beta", "Topic :: System :: Monitoring"]')
        lines = Project(tree, settings()).metadata().splitlines()
        self.assertIn("Keywords: AI agents,session replay", lines)
        self.assertEqual([line for line in lines if line.startswith("Classifier: ")],
                         ["Classifier: Development Status :: 4 - Beta", "Classifier: Topic :: System :: Monitoring"])

    def test_keywords_or_classifiers_the_metadata_cannot_hold_stop_the_release(self):
        """A keyword with a comma would read as two; a License classifier can't stand beside a license expression
        (PEP 639); a classifier is a trove classifier's 'A :: B' text."""
        for added, said in (('keywords = ["AI agents, bots"]', "keywords"),
                            ('license = "MIT"\nclassifiers = ["License :: OSI Approved :: MIT License"]', "PEP 639"),
                            ('classifiers = ["Monitoring"]', "classifiers")):
            with self.subTest(added=added):
                tree = make_tree(self)
                edit_pyproject(tree, NO_DEPENDENCIES, NO_DEPENDENCIES + "\n" + added)
                with self.assertRaisesRegex(ReleaseError, said):
                    Project(tree, settings()).metadata()

    def test_entry_points_name_the_command(self):
        self.assertEqual(Project(make_tree(self), settings()).entry_points(),
                         "[console_scripts]\nagentcake = agentcake.cli:main\n")

    def test_project_urls_become_project_url_fields_in_their_order(self):
        tree = make_tree(self)
        edit_pyproject(tree, "[project.scripts]", '[project.urls]\nSource = "https://example.com/source"\n'
                       'Issues = "https://example.com/issues"\n\n[project.scripts]')
        lines = Project(tree, settings()).metadata().splitlines()
        self.assertEqual([line for line in lines if line.startswith("Project-URL: ")],
                         ["Project-URL: Source, https://example.com/source",
                          "Project-URL: Issues, https://example.com/issues"])

    def test_a_link_label_the_metadata_cannot_hold_stops_the_release(self):
        """Core metadata: a label of at most 32 characters, then a comma and the address."""
        for label in ("A label of more than thirty-two characters", "Source, mirror"):
            with self.subTest(label=label):
                tree = make_tree(self)
                edit_pyproject(tree, "[project.scripts]",
                               f'[project.urls]\n"{label}" = "https://example.com/"\n\n[project.scripts]')
                with self.assertRaisesRegex(ReleaseError, r"\[project\.urls\]"):
                    Project(tree, settings()).metadata()


class Links(unittest.TestCase):
    """The repository's own [project.urls], which PyPI lists as the project's links."""

    def test_each_label_is_one_pypi_knows(self):
        """PyPA's well-known labels, compared as the specification says: lower case, without punctuation or spaces."""
        labels = [label for label, _ in Project(ROOT, settings()).project_urls()]
        self.assertTrue(labels)
        for label in labels:
            normal = "".join(c for c in label if c not in string.punctuation and not c.isspace()).lower()
            self.assertIn(normal, WELL_KNOWN_LABELS, label)

    def test_each_link_is_readmes_repository_and_a_file_is_at_this_release(self):
        """The same repository README links to; a link to a file names this release's tag, as README's links do."""
        with open(README_MD, encoding="utf-8") as f:
            readme_repositories = repositories(f.read())
        _, tag = release_tag()
        for label, url in Project(ROOT, settings()).project_urls():
            with self.subTest(label=label):
                self.assertEqual(repositories(url), readme_repositories)
                at = re.search(r"/(?:blob|tree)/([^/]+)/", url)
                if at:
                    self.assertEqual(at.group(1), tag)


class Classifiers(unittest.TestCase):
    """The repository's own classifiers and links, which PyPI shows and searches."""

    def test_the_python_versions_named_are_those_the_tests_run_on(self):
        with open(os.path.join(ROOT, ".github", "workflows", "tests.yml"), encoding="utf-8") as f:
            tested = set(re.findall(r'python: "(\d+\.\d+)"', f.read()))
        project = Project(ROOT, settings())
        found = project.classifiers(project.table.get("license"))
        named = {item.rsplit(" :: ", 1)[1] for item in found
                 if re.fullmatch(r"Programming Language :: Python :: \d+\.\d+", item)}
        self.assertEqual(named, tested)  # only what a run of the tests shows, no more
        for item in ("Programming Language :: Python :: 3 :: Only", "Development Status :: 4 - Beta"):
            self.assertIn(item, found)
        self.assertFalse([item for item in found if item.startswith("License :: ")])

    def test_the_project_links_to_its_documentation(self):
        self.assertIn("Documentation", dict(Project(ROOT, settings()).project_urls()))


class Files(unittest.TestCase):
    def test_package_files_leave_out_compiled_python_and_junk(self):
        tree = make_tree(self, {"agentcake/__pycache__/cli.cpython-314.pyc": "x", "agentcake/old.pyc": "x",
                                "agentcake/.DS_Store": "x", "agentcake/web/node_modules/dep/index.js": "x",
                                "agentcake/web/index.html": "<!doctype html>\n"})
        names = [name for name, _, _ in Project(tree, settings()).package_files()]
        self.assertEqual(names, ["agentcake/__init__.py", "agentcake/cli.py", "agentcake/data/product.json",
                                 "agentcake/web/index.html"])

    def test_package_files_leave_out_cake_js_sources_and_keep_their_licences(self):
        tree = make_tree(self, {"agentcake/static/cake.js": "/*! built */\n", "agentcake/static/src/part.js": "x\n",
                                "agentcake/static/src/vendored.LICENSE.txt": "made-up licence text\n"})
        names = [name for name, _, _ in Project(tree, settings()).package_files()]
        self.assertIn("agentcake/static/cake.js", names)
        self.assertIn("agentcake/static/src/vendored.LICENSE.txt", names)
        self.assertNotIn("agentcake/static/src/part.js", names)

    def test_package_files_say_which_are_executable(self):
        tree = make_tree(self, {"agentcake/tool.sh": "#!/bin/sh\n"}, executable=("agentcake/tool.sh",))
        flags = {name: executable for name, _, executable in Project(tree, settings()).package_files()}
        self.assertTrue(flags["agentcake/tool.sh"])
        self.assertFalse(flags["agentcake/cli.py"])

    def test_names_follow_the_wheel_and_source_distribution_formats(self):
        tree = make_tree(self)
        edit_pyproject(tree, 'name = "agentcake"', 'name = "Agent.Cake-Tool"')
        project = Project(tree, settings())
        self.assertEqual(project.wheel_name(), f"agent_cake_tool-{VERSION}-py3-none-any.whl")
        self.assertEqual(project.dist_info(), f"agent_cake_tool-{VERSION}.dist-info")
        self.assertEqual(project.sdist_base(), f"agent_cake_tool-{VERSION}")


if __name__ == "__main__":
    unittest.main()
