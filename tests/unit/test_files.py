import hashlib
import pickle
import tarfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pyiron_snippets.files import DirectoryObject


class TestFiles(unittest.TestCase):
    def setUp(self):
        self.directory = DirectoryObject("test")

    def tearDown(self):
        self.directory.delete()

    def test_directory_instantiation(self):
        directory = DirectoryObject(Path("test"))
        self.assertEqual(directory.path, self.directory.path)
        directory = DirectoryObject(self.directory)
        self.assertEqual(directory.path, self.directory.path)
        directory = DirectoryObject()
        self.assertTrue(str(directory.path).startswith("data"))
        self.assertEqual(len(str(directory.path)), 37)

    def test_directory_invalid_type_raises(self):
        with self.assertRaises(TypeError):
            DirectoryObject(directory=42)

    def test_generate_unique_directory_no_nesting_when_directory_is_none(self):
        directory = DirectoryObject(directory=None, generate_unique_directory=True)
        try:
            # Path should have only one component (no nested UUID subdirectory)
            self.assertEqual(len(directory.path.parts), 1)
            self.assertTrue(str(directory.path).startswith("data_"))
        finally:
            directory.delete()

    def test_protected(self):
        directory = DirectoryObject("protected", protected=True)
        self.assertTrue(directory._protected)
        directory = DirectoryObject("protected")
        self.assertTrue(directory._protected)
        directory.delete()
        directory = DirectoryObject("protected")
        self.assertFalse(directory._protected)
        directory.delete()

    def test_directory_exists(self):
        self.assertTrue(Path("test").exists() and Path("test").is_dir())

    def test_write(self):
        with self.assertWarns(DeprecationWarning):
            path = self.directory.write(file_name="test.txt", content="something")
        self.assertEqual(Path("test/test.txt"), path)
        self.assertTrue(self.directory.file_exists("test.txt"))
        self.assertTrue(
            "test/test.txt"
            in [ff.replace("\\", "/") for ff in self.directory.list_content()["file"]]
        )
        self.assertEqual(len(self.directory), 1)

    def test_dump(self):
        path = self.directory.dump(file_name="test.txt", content="something")
        self.assertEqual(Path("test/test.txt"), path)
        self.assertTrue(self.directory.file_exists("test.txt"))
        self.assertTrue(
            "test/test.txt"
            in [ff.replace("\\", "/") for ff in self.directory.list_content()["file"]]
        )
        self.assertEqual(len(self.directory), 1)

    def test_dump_with_generated_file_name(self):
        content = "something"
        expected_file_name = (
            f"file_{hashlib.sha256(content.encode()).hexdigest()[:16]}.dat"
        )
        path = self.directory.dump(content=content)

        self.assertEqual(Path("test") / expected_file_name, path)
        self.assertTrue(self.directory.file_exists(expected_file_name))
        with path.open() as f:
            self.assertEqual(content, f.read())

    def test_dump_rejects_path_outside_directory(self):
        outside_path = self.directory.path.parent / "outside.txt"

        with self.assertRaisesRegex(
            ValueError, "file_name must resolve within the directory"
        ):
            self.directory.dump(file_name="../outside.txt", content="something")

        self.assertFalse(outside_path.exists())

    def test_del(self):
        self.directory = DirectoryObject("something")
        self.assertTrue(Path("something").exists())
        self.directory = None
        self.assertFalse(Path("something").exists())
        self.directory = DirectoryObject("something")
        self.assertTrue(Path("something").exists())
        _ = pickle.dumps(self.directory)
        self.directory = DirectoryObject("something_else")
        self.assertTrue(Path("something").exists())
        self.directory = DirectoryObject("something")

    def test_pickle_round_trip(self):
        self.directory.dump("content", "file.txt")
        self.directory.extra = "preserved"
        for protocol in range(pickle.HIGHEST_PROTOCOL + 1):
            with self.subTest(protocol=protocol):
                restored = pickle.loads(pickle.dumps(self.directory, protocol=protocol))
                self.assertEqual(restored.path, self.directory.path)
                self.assertEqual(restored.extra, "preserved")
                self.assertTrue(restored._protected)
                self.assertEqual(restored.get_path("file.txt").read_text(), "content")
                del restored
                self.assertTrue(self.directory.file_exists("file.txt"))

    def test_unpickle_legacy_path_state(self):
        self.directory.dump("content", "file.txt")
        legacy_states = (
            self.directory.path.__getstate__(),
            (None, {"_parts": list(self.directory.path.parts)}),
        )
        for state in legacy_states:
            with self.subTest(state=state):
                with patch.object(DirectoryObject, "__getstate__", return_value=state):
                    data = pickle.dumps(self.directory)
                restored = pickle.loads(data)
                self.assertEqual(restored.path, self.directory.path)
                self.assertTrue(restored._protected)
                self.assertEqual(restored.get_path("file.txt").read_text(), "content")
                del restored
                self.assertTrue(self.directory.file_exists("file.txt"))

    def test_create_subdirectory(self):
        _ = self.directory.create_subdirectory("another_test")
        self.assertTrue(Path("test/another_test").exists())

    def test_create_subdirectory_with_generated_name(self):
        subdirectory = self.directory.create_subdirectory()
        self.assertTrue(subdirectory.path.exists())
        self.assertEqual(Path("test"), subdirectory.path.parent)
        self.assertTrue(subdirectory.path.name.startswith("subdir_"))

    def test_is_empty(self):
        self.assertTrue(self.directory.is_empty())
        self.directory.dump(file_name="test.txt", content="something")
        self.assertFalse(self.directory.is_empty())

    def test_delete(self):
        self.assertTrue(
            Path("test").exists() and Path("test").is_dir(),
            msg="Sanity check on initial state",
        )
        self.directory.dump(file_name="test.txt", content="something")
        self.directory.delete(only_if_empty=True)
        self.assertFalse(
            self.directory.is_empty(),
            msg="Flag argument on delete should have prevented removal",
        )
        self.directory.delete()
        self.assertFalse(
            Path("test").exists(), msg="Delete should remove the entire directory"
        )
        self.directory = DirectoryObject("test")  # Rebuild it so the tearDown works

    def test_remove(self):
        self.directory.dump(file_name="test1.txt", content="something")
        self.directory.dump(file_name="test2.txt", content="something")
        self.directory.dump(file_name="test3.txt", content="something")
        self.assertEqual(3, len(self.directory), msg="Sanity check on initial state")
        self.directory.remove_files("test1.txt", "test2.txt")
        self.assertEqual(
            1,
            len(self.directory),
            msg="Should be able to remove multiple files at once",
        )
        self.directory.remove_files("not even there", "nor this")
        self.assertEqual(
            1,
            len(self.directory),
            msg="Removing non-existent things should have no effect",
        )
        self.directory.remove_files("test3.txt")
        self.assertEqual(
            0,
            len(self.directory),
            msg="Should be able to remove just one file",
        )

    def test_compress(self):
        while Path("test.tar.gz").exists():
            Path("test.tar.gz").unlink()
        self.directory.dump(file_name="test1.txt", content="something")
        self.directory.dump(file_name="test2.txt", content="something")
        self.directory.compress(exclude_files=["test1.txt"])
        self.assertTrue(Path("test.tar.gz").exists())
        with tarfile.open("test.tar.gz", "r:*") as f:
            content = [name for name in f.getnames()]
            self.assertNotIn(
                "test1.txt", content, msg="Excluded file should not be in archive"
            )
            self.assertIn(
                "test2.txt", content, msg="Included file should be in archive"
            )
        self.assertFalse(
            self.directory.file_exists("test2.txt"),
            msg="Compressed files should not be in the directory",
        )
        self.assertTrue(
            self.directory.file_exists("test1.txt"),
            msg="Excluded file should still be in the directory",
        )
        # Test that compressing again does not raise an error
        self.directory.compress()
        self.assertTrue(Path("test.tar.gz").exists())
        self.directory.decompress()
        self.assertTrue(
            self.directory.file_exists("test2.txt"),
            msg="Decompressed files should be back in the directory",
        )
        self.assertFalse(
            Path("test.tar.gz").exists(),
            msg="Archive should be deleted after decompression",
        )


if __name__ == "__main__":
    unittest.main()
