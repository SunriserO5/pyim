import os
import shutil
import sys
import unicodedata
from copy import deepcopy

# Global variables
content = [""]  # List of lines
line_cursor = 0  # Current line index
row_cursor = 0  # Current character position
preferred_col = 0  # Desired column, kept when moving up/down over short lines
show_row_cursor = True  # Draw the block cursor (like vim's normal mode)
show_line_cursor = False  # Highlight the whole current line (cursorline)
scroll_top = 0  # First buffer line shown on screen
undo_stack = []  # Undo history
last_command = None  # Last editing command
last_text = None  # Last text used
copied_lines = None  # Copied content
current_file = None  # Path of the file being edited
saved_text = ""  # Snapshot of content as last saved/loaded (for dirty check)
quit_pending = False  # True after the first "q" with unsaved changes


# Only these commands change the document and should create an undo point
MODIFYING_COMMANDS = {'i', 'a', 'x', 'dw', 'p', 'P', 'dd', 'o', 'O'}
MAX_UNDO = 100  # Cap the undo history

# ANSI escape sequences
CURSOR_ON = "\033[7m"  # reverse video: the vim-like block cursor
CURSOR_OFF = "\033[27m"
STATUS_BG = "\033[7m"  # reverse video status line
CURSORLINE_BG = "\033[100m"  # subtle background for the current line
RESET = "\033[0m"

def save_state():
    """Save current state for undo"""
    undo_stack.append({
        'content': deepcopy(content),
        'line_cursor': line_cursor,
        'row_cursor': row_cursor,
        'preferred_col': preferred_col,
        'show_row_cursor': show_row_cursor,
        'show_line_cursor': show_line_cursor
    })
    # Drop the oldest snapshot when the history is full
    if len(undo_stack) > MAX_UNDO:
        undo_stack.pop(0)

def undo():
    """Undo last change"""
    global content, line_cursor, row_cursor, preferred_col
    global show_row_cursor, show_line_cursor
    if not undo_stack:
        print("没有可撤销的操作")
        return
    state = undo_stack.pop()
    content = state['content']
    line_cursor = state['line_cursor']
    row_cursor = state['row_cursor']
    preferred_col = state['preferred_col']
    show_row_cursor = state['show_row_cursor']
    show_line_cursor = state['show_line_cursor']

def move_cursor_left():
    """Move cursor left"""
    global row_cursor, preferred_col
    if row_cursor > 0:
        row_cursor -= 1
    preferred_col = row_cursor

def move_cursor_right():
    """Move cursor right"""
    global row_cursor, preferred_col
    if row_cursor < len(content[line_cursor]):
        row_cursor += 1
    preferred_col = row_cursor

def move_cursor_up():
    """Move cursor up, restoring the desired column"""
    global line_cursor, row_cursor
    if line_cursor > 0:
        line_cursor -= 1
        row_cursor = min(preferred_col, len(content[line_cursor]))

def move_cursor_down():
    """Move cursor down, restoring the desired column"""
    global line_cursor, row_cursor
    if line_cursor < len(content) - 1:
        line_cursor += 1
        row_cursor = min(preferred_col, len(content[line_cursor]))

def move_to_line_start():
    """Move to start of line"""
    global row_cursor, preferred_col
    row_cursor = 0
    preferred_col = 0

def move_to_line_end():
    """Move to end of line"""
    global row_cursor, preferred_col
    row_cursor = len(content[line_cursor])
    preferred_col = row_cursor

def find_next_word_start(line, pos):
    """Return the start index of the next word after pos (spaces/tabs aware)"""
    while pos < len(line) and not line[pos].isspace():
        pos += 1
    while pos < len(line) and line[pos].isspace():
        pos += 1
    return pos

def move_to_next_word():
    """Move to next word start"""
    global row_cursor, preferred_col
    line = content[line_cursor]
    row_cursor = find_next_word_start(line, row_cursor)
    preferred_col = row_cursor

def move_to_prev_word():
    """Move to previous word start"""
    global row_cursor, preferred_col
    line = content[line_cursor]
    pos = row_cursor - 1

    # Skip whitespace backwards
    while pos >= 0 and line[pos].isspace():
        pos -= 1

    # Skip to start of word
    while pos >= 0 and not line[pos].isspace():
        pos -= 1

    row_cursor = max(pos + 1, 0)
    preferred_col = row_cursor

def insert_text(text):
    """Insert text at cursor"""
    global content, row_cursor, preferred_col
    text = text or ""
    line = content[line_cursor]
    content[line_cursor] = line[:row_cursor] + text + line[row_cursor:]
    row_cursor += len(text)
    preferred_col = row_cursor

def append_text(text):
    """Append text after the character under the cursor"""
    global row_cursor
    if row_cursor < len(content[line_cursor]):
        row_cursor += 1
    insert_text(text)

def delete_char():
    """Delete character at cursor"""
    global content, row_cursor, preferred_col
    line = content[line_cursor]
    if row_cursor < len(line):
        content[line_cursor] = line[:row_cursor] + line[row_cursor+1:]
        preferred_col = row_cursor

def delete_word():
    """Delete from cursor to the start of the next word"""
    global content, row_cursor, preferred_col
    line = content[line_cursor]
    start = row_cursor
    end = find_next_word_start(line, start)
    if end > start:
        content[line_cursor] = line[:start] + line[end:]
        row_cursor = start
        preferred_col = start

def copy_line():
    """Copy current line"""
    global copied_lines
    copied_lines = content[line_cursor]

def first_non_blank(text):
    """Index of the first non-whitespace character (0 for blank lines)"""
    return len(text) - len(text.lstrip())

def paste_below():
    """Paste below the current line, cursor lands on the pasted line"""
    global content, line_cursor, row_cursor, preferred_col
    if copied_lines is not None:
        content.insert(line_cursor + 1, copied_lines)
        line_cursor += 1
        row_cursor = first_non_blank(copied_lines)
        preferred_col = row_cursor

def paste_above():
    """Paste above the current line, cursor lands on the pasted line"""
    global content, row_cursor, preferred_col
    if copied_lines is not None:
        content.insert(line_cursor, copied_lines)
        row_cursor = first_non_blank(copied_lines)
        preferred_col = row_cursor

def delete_line():
    """Delete current line"""
    global content, line_cursor, row_cursor, preferred_col
    if len(content) > 1:
        del content[line_cursor]
        if line_cursor >= len(content):
            line_cursor = len(content) - 1
        row_cursor = min(row_cursor, len(content[line_cursor]))
    else:
        content[line_cursor] = ""
        row_cursor = 0
    preferred_col = row_cursor

def insert_empty_below():
    """Insert empty line below"""
    global content, row_cursor, line_cursor, preferred_col
    content.insert(line_cursor + 1, "")
    line_cursor += 1
    row_cursor = 0
    preferred_col = 0

def insert_empty_above():
    """Insert empty line above"""
    global content, row_cursor, preferred_col
    content.insert(line_cursor, "")
    row_cursor = 0
    preferred_col = 0

def is_modified():
    """True when the buffer differs from what was last saved/loaded"""
    return "\n".join(content) != saved_text

def save_file(path=None):
    """Write the buffer to disk (W command)"""
    global current_file, saved_text
    target = path or current_file
    if not target:
        print("未指定文件名，用法：W <文件名>，例如 W test.txt")
        return
    data = "\n".join(content)
    try:
        with open(target, 'w', encoding='utf-8') as f:
            f.write(data)
    except OSError as e:
        print(f"保存失败：{e}")
        return
    current_file = target
    saved_text = data
    print(f"已保存 {len(content)} 行到 {os.path.abspath(target)}")

def load_file(path=None):
    """Read a file into the buffer (E command)"""
    global content, line_cursor, row_cursor, preferred_col
    global current_file, saved_text
    target = path or current_file
    if not target:
        print("未指定文件名，用法：E <文件名>，例如 E test.txt")
        return
    try:
        with open(target, 'r', encoding='utf-8-sig') as f:  # strips a UTF-8 BOM
            data = f.read()
    except UnicodeDecodeError:
        try:  # fall back to the Windows default encoding
            with open(target, 'r', encoding='gbk') as f:
                data = f.read()
        except (OSError, UnicodeDecodeError) as e:
            print(f"打开失败：{e}")
            return
    except OSError as e:
        print(f"打开失败：{e}")
        return
    content = data.split("\n") if data else [""]
    line_cursor = 0
    row_cursor = 0
    preferred_col = 0
    current_file = target
    saved_text = "\n".join(content)
    # A freshly loaded buffer starts a new undo history
    undo_stack.clear()
    print(f"已载入 {os.path.abspath(target)}（{len(content)} 行）")

def repeat_last_command():
    """Repeat last command"""
    global last_command, last_text
    if last_command:
        execute_command(last_command, last_text)

def term_size():
    """Terminal size as (columns, lines), with a safe fallback"""
    size = shutil.get_terminal_size((80, 24))
    return max(size.columns, 20), max(size.lines, 8)

def display_width(text):
    """Terminal columns used by text (CJK wide characters count as 2)"""
    return sum(2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1 for ch in text)

def truncate_to_width(text, width):
    """Cut text so it never exceeds `width` terminal columns"""
    out = []
    used = 0
    for ch in text:
        w = 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1
        if used + w > width:
            break
        out.append(ch)
        used += w
    return "".join(out)

def pad_to_width(text, width):
    """Pad text with spaces up to `width` terminal columns"""
    text = truncate_to_width(text, width)
    return text + " " * max(0, width - display_width(text))

def render_buffer_line(i, width):
    """Render one buffer line with the block cursor.

    Returns (text_with_ansi, plain_length). Long lines scroll horizontally
    so the cursor always stays visible (a "<" marks the hidden left part).
    """
    line = content[i]
    is_cursor_line = (i == line_cursor)
    start = 0
    if is_cursor_line and row_cursor >= width:
        start = row_cursor - width + 2  # keep one column for the "<" marker
    body = line[start:start + width]
    plain_len = display_width(body) + (1 if start > 0 else 0)

    if is_cursor_line and show_row_cursor:
        pos = row_cursor - start
        if pos < len(body):
            # Reverse video over the character under the cursor: a real block cursor
            body = body[:pos] + CURSOR_ON + body[pos] + CURSOR_OFF + body[pos + 1:]
        elif pos == len(body):
            body = body + CURSOR_ON + " " + CURSOR_OFF

    return ("<" + body if start > 0 else body), plain_len

def display_content():
    """Redraw the whole screen like vim: buffer, status line, command line"""
    global scroll_top
    width, height = term_size()
    buf_rows = max(1, height - 3)  # keep 2 rows for status/command + 1 blank row

    # Scroll the viewport so the cursor line stays visible
    if line_cursor < scroll_top:
        scroll_top = line_cursor
    elif line_cursor >= scroll_top + buf_rows:
        scroll_top = line_cursor - buf_rows + 1
    scroll_top = max(0, min(scroll_top, max(0, len(content) - 1)))

    out = ["\033[?25l", "\033[2J"]  # hide cursor, clear screen
    for r in range(buf_rows):
        i = scroll_top + r
        out.append(f"\033[{r + 1};1H\033[K")
        if i < len(content):
            text, plain_len = render_buffer_line(i, width)
            if show_line_cursor and i == line_cursor:
                pad = max(0, width - plain_len)
                out.append(CURSORLINE_BG + text + " " * pad + RESET)
            else:
                out.append(text)
        else:
            out.append("\033[34m~\033[0m")  # vim-style marker past end of buffer

    # Status line: "file" [+]  line,col
    name = f'"{os.path.basename(current_file)}"' if current_file else '""'
    flag = " [+]" if is_modified() else ""
    left = name + flag
    right = f"{line_cursor + 1},{row_cursor + 1}"
    gap = max(1, width - display_width(left) - display_width(right))
    status = pad_to_width(left + " " * gap + right, width)
    out.append(f"\033[{buf_rows + 1};1H\033[K{STATUS_BG}{status}{RESET}")

    # Command line on the second-to-last row (the last row absorbs the newline)
    out.append(f"\033[{buf_rows + 2};1H\033[K> \033[?25h")
    sys.stdout.write("".join(out))
    sys.stdout.flush()


help_menu= "Available commands:\n?    - Help menu\n.    - Toggle block cursor\n;    - Toggle cursorline highlight\nh    - Move left\nj    - Move down\nk    - Move up\nl    - Move right\n^    - Line start\n$    - Line end\nw    - Next word\nb    - Previous word\niX   - Insert X\naX   - Append X\nx    - Delete char\ndw   - Delete word\nyy   - Copy line\np    - Paste below\nP    - Paste above\ndd   - Delete line\no    - Insert line below\nO    - Insert line above\nu    - Undo\nr    - Repeat last edit\ns    - Refresh display\nW<file> - Save to file\nE<file> - Load file\nq    - Quit"

def display_help():
    """Full-screen help page (like vim's :help); press q to go back"""
    lines = help_menu.split("\n")
    top = 0  # first visible help line

    while True:
        width, height = term_size()
        buf_rows = max(1, height - 3)
        max_top = max(0, len(lines) - buf_rows)
        top = max(0, min(top, max_top))

        out = ["\033[?25l", "\033[2J"]  # hide cursor, clear screen
        for r in range(buf_rows):
            out.append(f"\033[{r + 1};1H\033[K")
            i = top + r
            if i < len(lines):
                out.append(truncate_to_width(lines[i], width))
            else:
                out.append("\033[34m~\033[0m")  # vim-style marker past end

        # Status line: how to leave this page, plus scroll position if needed
        hint = "press q to go back"
        if max_top > 0:
            last = min(top + buf_rows, len(lines))
            hint += f"   j/k 滚动  {top + 1}-{last}/{len(lines)}"
        status = pad_to_width(hint, width)
        out.append(f"\033[{buf_rows + 1};1H\033[K{STATUS_BG}{status}{RESET}")

        # Command line on the second-to-last row (the last row absorbs the newline)
        out.append(f"\033[{buf_rows + 2};1H\033[K> \033[?25h")
        sys.stdout.write("".join(out))
        sys.stdout.flush()

        try:
            key = input("")
        finally:
            sys.stdout.write("\033[?25l")

        key = key.strip()
        if key == 'q':
            return
        if key == 'j':
            top += 1
        elif key == 'k':
            top -= 1




def execute_command(cmd, text=None):
    """Execute given command"""
    global last_command, last_text, show_row_cursor, show_line_cursor, quit_pending

    if cmd != 'q':
        quit_pending = False

    # Only document-changing commands create an undo point
    if cmd in MODIFYING_COMMANDS:
        save_state()

    if cmd == '?':
        display_help()
    elif cmd == 'h':
        move_cursor_left()
    elif cmd == 'j':
        move_cursor_down()
    elif cmd == 'k':
        move_cursor_up()
    elif cmd == 'l':
        move_cursor_right()
    elif cmd == '^':
        move_to_line_start()
    elif cmd == '$':
        move_to_line_end()
    elif cmd == 'w':
        move_to_next_word()
    elif cmd == 'b':
        move_to_prev_word()
    elif cmd == 'i':
        insert_text(text)
        last_command = cmd
        last_text = text or ""
    elif cmd == 'a':
        append_text(text)
        last_command = cmd
        last_text = text or ""
    elif cmd == 'x':
        delete_char()
        last_command = cmd
    elif cmd == 'dw':
        delete_word()
        last_command = cmd
    elif cmd == 'yy':
        copy_line()
    elif cmd == 'p':
        paste_below()
        last_command = cmd
    elif cmd == 'P':
        paste_above()
        last_command = cmd
    elif cmd == 'dd':
        delete_line()
        last_command = cmd
    elif cmd == 'o':
        insert_empty_below()
        last_command = cmd
    elif cmd == 'O':
        insert_empty_above()
        last_command = cmd
    elif cmd == 'u':
        undo()
    elif cmd == 'r':
        repeat_last_command()
    elif cmd == 's':
        pass  # the main loop redraws the buffer after every command
    elif cmd == 'W':
        save_file(text)
    elif cmd == 'E':
        load_file(text)
    elif cmd == 'q':
        if is_modified() and not quit_pending:
            quit_pending = True
            print("有未保存的修改，再输入一次 q 确认退出（或用 W 保存）")
        else:
            sys.exit(0)
    else:
        print(f"未知命令：{cmd}（输入 ? 查看帮助）")



def main():
    """Main program loop"""
    try:
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

    # Optionally load a file given on the command line
    if len(sys.argv) > 1:
        load_file(sys.argv[1])

    # Steady block cursor, just like vim's normal mode
    sys.stdout.write("\033[2 q")
    try:
        while True:
            # Full-screen redraw; this also prints the "> " prompt and
            # leaves the terminal cursor blinking on the command line
            display_content()

            try:
                raw = input("")
            finally:
                sys.stdout.write("\033[?25l")

            if not raw.strip():
                continue

            # Parse command: i/a keep the text verbatim, W/E take a filename
            if raw[0] in ('i', 'a'):
                cmd, text = raw[0], raw[1:]
            elif raw[0] in ('W', 'E'):
                cmd, text = raw[0], raw[1:].strip()
            else:
                cmd, text = raw.strip(), None

            try:
                execute_command(cmd, text)
            except Exception as e:
                print(f"命令执行出错：{e}")

    except (EOFError, KeyboardInterrupt):
        pass
    finally:
        # Restore the default cursor shape/visibility and move below the canvas
        sys.stdout.write("\033[0 q\033[?25h\n")
        sys.stdout.flush()

if __name__ == "__main__":
    main()
