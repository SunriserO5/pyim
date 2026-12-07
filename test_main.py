import contextlib
import io
import os
import tempfile
import unittest
from unittest.mock import patch

import main


class MainTests(unittest.TestCase):
    def setUp(self):
        main.content = [""]
        main.line_cursor = 0
        main.row_cursor = 0
        main.preferred_col = 0
        main.show_row_cursor = True
        main.show_line_cursor = False
        main.scroll_top = 0
        main.undo_stack = []
        main.last_command = None
        main.last_text = None
        main.copied_lines = None
        main.current_file = None
        main.saved_text = ""
        main.quit_pending = False

    def test_vertical_movement_restores_preferred_column(self):
        main.content = ["abcdef", "xy", "123456"]
        main.row_cursor = 5
        main.preferred_col = 5

        main.execute_command("j")
        self.assertEqual((main.line_cursor, main.row_cursor), (1, 2))
        main.execute_command("j")
        self.assertEqual((main.line_cursor, main.row_cursor), (2, 5))

    def test_word_movement_handles_spaces_and_tabs(self):
        main.content = ["one \t two"]

        main.execute_command("w")
        self.assertEqual(main.row_cursor, 6)
        main.execute_command("b")
        self.assertEqual(main.row_cursor, 0)

    def test_insert_append_and_delete_commands(self):
        main.content = ["abc"]
        main.row_cursor = 1

        main.execute_command("i", "X")
        self.assertEqual((main.content, main.row_cursor), (["aXbc"], 2))
        main.execute_command("a", "Y")
        self.assertEqual((main.content, main.row_cursor), (["aXbYc"], 4))
        main.execute_command("x")
        self.assertEqual(main.content, ["aXbY"])

        main.content = ["one two"]
        main.row_cursor = 0
        main.execute_command("dw")
        self.assertEqual(main.content, ["two"])

    def test_delete_word_removes_word_and_following_whitespace(self):
        main.content = ["one \t two"]

        main.execute_command("dw")

        self.assertEqual(main.content, ["two"])
        self.assertEqual(main.row_cursor, 0)

    def test_delete_line_keeps_one_line_and_clamps_cursor(self):
        main.content = ["first", "second"]
        main.line_cursor = 1
        main.row_cursor = 6

        main.execute_command("dd")
        self.assertEqual(main.content, ["first"])
        self.assertEqual((main.line_cursor, main.row_cursor), (0, 5))

        main.execute_command("dd")
        self.assertEqual(main.content, [""])
        self.assertEqual(main.row_cursor, 0)

    def test_copy_and_paste_preserve_indentation_and_cursor(self):
        main.content = ["first", "  second"]
        main.line_cursor = 1

        main.execute_command("yy")
        main.execute_command("p")
        self.assertEqual(main.content, ["first", "  second", "  second"])
        self.assertEqual((main.line_cursor, main.row_cursor), (2, 2))

        main.execute_command("P")
        self.assertEqual(main.content, ["first", "  second", "  second", "  second"])
        self.assertEqual((main.line_cursor, main.row_cursor), (2, 2))

    def test_undo_restores_content_and_cursor(self):
        main.content = ["abc"]
        main.row_cursor = 1

        main.execute_command("i", "X")
        main.execute_command("u")

        self.assertEqual(main.content, ["abc"])
        self.assertEqual(main.row_cursor, 1)

    def test_empty_undo_stack_reports_no_operation(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main.execute_command("u")
        self.assertIn("没有可撤销的操作", output.getvalue())

    def test_modified_state_tracks_buffer_against_saved_text(self):
        main.content = ["saved"]
        main.saved_text = "saved"
        self.assertFalse(main.is_modified())

        main.content[0] = "changed"
        self.assertTrue(main.is_modified())

    def test_save_and_load_utf8_bom_reset_buffer_and_undo(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "note.txt")
            with open(path, "wb") as file:
                file.write(b"\xef\xbb\xbfhello\nworld")

            main.content = ["old"]
            main.undo_stack = [{"content": ["old"]}]
            with contextlib.redirect_stdout(io.StringIO()):
                main.load_file(path)

            self.assertEqual(main.content, ["hello", "world"])
            self.assertEqual(main.current_file, path)
            self.assertEqual(main.saved_text, "hello\nworld")
            self.assertEqual(main.undo_stack, [])
            self.assertFalse(main.is_modified())

            main.content[1] = "世界"
            with contextlib.redirect_stdout(io.StringIO()):
                main.save_file()
            with open(path, "r", encoding="utf-8") as file:
                self.assertEqual(file.read(), "hello\n世界")
            self.assertEqual(main.saved_text, "hello\n世界")
            self.assertFalse(main.is_modified())

    def test_load_falls_back_to_gbk(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "gbk.txt")
            with open(path, "wb") as file:
                file.write("中文".encode("gbk"))

            with contextlib.redirect_stdout(io.StringIO()):
                main.load_file(path)

            self.assertEqual(main.content, ["中文"])
            self.assertEqual(main.saved_text, "中文")

    def test_load_empty_file_produces_one_empty_line(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "empty.txt")
            with open(path, "w", encoding="utf-8") as file:
                file.write("")

            with contextlib.redirect_stdout(io.StringIO()):
                main.load_file(path)

            self.assertEqual(main.content, [""])

    def test_save_without_filename_reports_usage(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main.save_file()

        self.assertIn("未指定文件名", output.getvalue())
        self.assertIsNone(main.current_file)

    def test_display_width_truncation_and_padding_count_cjk_columns(self):
        self.assertEqual(main.display_width("a你"), 3)
        self.assertEqual(main.truncate_to_width("a你好", 3), "a你")
        self.assertEqual(main.pad_to_width("你", 4), "你  ")

    def test_quit_requires_confirmation_when_buffer_is_modified(self):
        main.content = ["changed"]
        main.saved_text = "saved"
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main.execute_command("q")

        self.assertTrue(main.quit_pending)
        self.assertIn("再输入一次 q", output.getvalue())
        with patch("main.sys.exit", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                main.execute_command("q")


if __name__ == "__main__":
    unittest.main()
