# test788 : file embed
import os
import shutil
import re
import base64
import zipfile

# ========== code generator ==========
def main_code():
    files = [ ]
    while True:
        path = input("filepath (ENTER to finish): ")
        if path in ["", "\n", "\r", "\r\n"]:
            break
        else:
            files.append(path)

    for tp in ["py", "js", "go", "java"]:
        if tp == "py":
            output = generate_python(files)
        elif tp == "js":
            output = generate_javascript(files)
        elif tp == "go":
            output = generate_go(files)
        elif tp == "java":
            output = generate_java(files)
        else:
            output = ""
        with open("Icons." + tp, 'w', encoding='utf-8') as f:
            f.write(output)

CHUNK_SIZE = 160 # max string len per line

def sanitize_name(filename): # convert filename to funcname
    name = os.path.basename(filename)
    name = os.path.splitext(name)[0]
    return re.sub(r'[^a-zA-Z0-9_]', '_', name)

def get_chunks(data_bytes): # encode data and split
    b64_str = base64.b64encode(data_bytes).decode('utf-8')
    return [b64_str[i:i+CHUNK_SIZE] for i in range(0, len(b64_str), CHUNK_SIZE)]

def generate_python(files): # python code
    lines = ["import base64", "", "class Icons:"]
    for filepath in files:
        func_name = sanitize_name(filepath)
        with open(filepath, 'rb') as f:
            chunks = get_chunks(f.read())
        
        lines.append(f"    @staticmethod")
        lines.append(f"    def {func_name}() -> bytes:")
        lines.append("        data = (")
        for chunk in chunks:
            lines.append(f"            '{chunk}'")
        lines.append("        )")
        lines.append("        return base64.b64decode(data)")
        lines.append("")
    return "\n".join(lines)

def generate_javascript(files): # javascript code
    lines = ["""
const isNode = (typeof window === 'undefined');
function _decode(parts) {
    const base64Str = parts.join('');
    if (isNode) {
        return Buffer.from(base64Str, 'base64');
    } else {
        const binaryString = atob(base64Str);
        const len = binaryString.length;
        const bytes = new Uint8Array(len);
        for (let i = 0; i < len; i++) {
            bytes[i] = binaryString.charCodeAt(i);
        }
        return bytes;
    }
}
    """, "export class Icons {"]

    for filepath in files:
        func_name = sanitize_name(filepath)
        with open(filepath, 'rb') as f:
            chunks = get_chunks(f.read())

        lines.append(f"static {func_name} = _decode([")
        for chunk in chunks:
            lines.append(f"    '{chunk}',")
        lines.append("]);")
        
    lines.append("}")
    return "\n".join(lines)

def generate_go(files): # golang code
    lines = [
        "package Icons", 
        "", 
        "import (", 
        '\t"encoding/base64"', 
        '\t"strings"', 
        ")", 
        "", 
        "type Icons struct {}", 
        ""
    ]
    for filepath in files:
        func_name = sanitize_name(filepath)
        func_name = func_name[0].upper() + func_name[1:]
        
        with open(filepath, 'rb') as f:
            chunks = get_chunks(f.read())

        lines.append(f"func (i *Icons) {func_name}() ([]byte, error) {{")
        lines.append("\tparts := []string{")
        for chunk in chunks:
            lines.append(f'\t\t"{chunk}",')
        lines.append("\t}")
        lines.append('\treturn base64.StdEncoding.DecodeString(strings.Join(parts, ""))')
        lines.append("}")
        lines.append("")
    return "\n".join(lines)

def generate_java(files): # java code
    lines = [
        "import java.util.Base64;", 
        "", 
        "public class Icons {",
    ]
    for filepath in files:
        func_name = sanitize_name(filepath)
        with open(filepath, 'rb') as f:
            chunks = get_chunks(f.read())
            
        lines.append(f"    public byte[] {func_name}() {{")
        lines.append("        StringBuilder sb = new StringBuilder();")
        for chunk in chunks:
            lines.append(f'        sb.append("{chunk}");')
        lines.append("        return Base64.getDecoder().decode(sb.toString());")
        lines.append("    }")
        lines.append("")
    lines.append("}")
    return "\n".join(lines)

# ========== picture-zip generator ==========
def main_zip():
    img_path = input("image path: ").strip()
    out_path = input("output path: ").strip()
    files = [ ]
    while True:
        path = input("target (ENTER to finish): ")
        if path in ["", "\n", "\r", "\r\n"]:
            break
        else:
            files.append(path)

    if os.path.getsize(img_path) > 2*1048576:
        print("image header with 2MiB+ can break file")
    create_zip(img_path, files, out_path)

def create_zip(image_path, input_paths, output_path):
    # copy image file
    try:
        with open(image_path, 'rb') as f_src:
            with open(output_path, 'wb') as f_dst:
                shutil.copyfileobj(f_src, f_dst)
        print(f"image file copied: {output_path}")
    except Exception as e:
        print(f"image file copy error: {e}")
        return

    # add zip data
    try:
        with zipfile.ZipFile(output_path, 'a', zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for target in input_paths:
                if os.path.isfile(target): # single file
                    name = os.path.basename(target)
                    zf.write(target, name)
                    print(f"added file {target} as {name}")
                
                elif os.path.isdir(target): # directory
                    abs_target = os.path.abspath(target)
                    parent_dir = os.path.dirname(abs_target)
                    for root, dirs, files in os.walk(target):
                        # add root dir
                        rel_path = os.path.relpath(root, parent_dir).replace("\\", "/")
                        if rel_path[-1] != '/':
                            rel_path += '/'
                        zf.writestr(rel_path, '')
                        print(f"added dir {rel_path}")
                        for file in files: # add files
                            full_path = os.path.join(root, file)
                            rel_path = os.path.relpath(full_path, parent_dir)
                            zf.write(full_path.replace("\\", "/"), rel_path)
                            print(f"added file {full_path} as {rel_path}")

        print(f"completed zip to {output_path}")
    except Exception as e:
        print(f"zip error: {e}")

# main_code()
# main_zip()
