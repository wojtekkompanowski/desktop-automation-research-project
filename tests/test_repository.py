import ast
import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
PYTHON_FILES = [
    ROOT / "main.py",
    ROOT / "silnik.py",
    ROOT / "tlumaczenia.py",
    ROOT / "ustawienia.py",
]


class RepositoryQualityTests(unittest.TestCase):
    def test_python_sources_compile(self):
        for path in PYTHON_FILES:
            with self.subTest(path=path.name):
                compile(path.read_text(encoding="utf-8"), str(path), "exec")

    def test_runtime_output_uses_log_helper(self):
        for path in (ROOT / "main.py", ROOT / "silnik.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            print_calls = [
                node
                for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "print"
            ]
            self.assertEqual(len(print_calls), 1, path.name)

    def test_translation_languages_have_matching_keys(self):
        namespace = {}
        exec((ROOT / "tlumaczenia.py").read_text(encoding="utf-8"), namespace)
        translations = namespace["TRANSLACJE"]
        self.assertEqual(set(translations["pl"]), set(translations["en"]))

    def test_asset_paths_are_relative(self):
        namespace = {"__name__": "repository_asset_check"}
        exec((ROOT / "ustawienia.py").read_text(encoding="utf-8"), namespace)
        paths = [
            namespace["PRIMARY_SCAN_TEMPLATE"],
            namespace["SECONDARY_SCAN_TEMPLATE"],
            namespace["TARGET_PANEL_ANCHOR"],
            *namespace["ACTION_SEQUENCE_IMAGES"],
            *namespace["SCAN_TEMPLATE_LIBRARY"],
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertFalse(pathlib.Path(path).is_absolute())
                self.assertEqual(pathlib.Path(path).parts[0], "assets")

    def test_private_service_code_is_absent(self):
        forbidden = (
            "DESKTOP_AUTOMATION_SERVER_URL",
            "DESKTOP_AUTOMATION_UPDATE_CHECK_URL",
            "DESKTOP_AUTOMATION_UPDATE_DOWNLOAD_URL",
            "czy_licencja_jest_wazna",
            "zweryfikuj_licencje_vps",
        )
        source = "\n".join(path.read_text(encoding="utf-8") for path in PYTHON_FILES)
        for value in forbidden:
            with self.subTest(value=value):
                self.assertNotIn(value, source)


if __name__ == "__main__":
    unittest.main()
