# test839 : file tagtrim
import os
import sys
import zipfile
import subprocess
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image

# ========== trim ==========
def main_trim(mode, groupname, path):
    gname = "group0" if groupname == "" else groupname
    path = abspath(path)

    if mode == 0: # trim zipfiles in path
        for name in os.listdir(path):
            unzip_trim(path + name, gname)

    else: # trim single folder
        names, groups = os.listdir(abspath(path)), { }
        for name in names: # group n-m.ext names
            group = name[:name.find("-")]
            if group not in groups:
                groups[group] = [ ]
            groups[group].append(name)

        keys = list(groups.keys())
        keys.sort( key=lambda x: int(x) )
        for grpname in groups: # order by number
            groups[grpname].sort( key=lambda x: int( x[x.find("-")+1:x.find(".")] ) )
            trim_series(path, groups[grpname], keys.index(grpname), gname)

# merge image, delete original
def merge_img(root, names, imgs, newname):
    print(f"{names} -> {newname}")
    canvas, pos = Image.new( "RGBA", ( max(x.size[0] for x in imgs), sum(x.size[1] for x in imgs) ) ), 0
    for img in imgs:
        canvas.paste( img, (0, pos) )
        pos = pos + img.size[1]
    canvas.save(newname)
    for name in names:
        os.remove(f"{root}{name}")

# trim single series (ordered input)
def trim_series(root, names, idx, gname):
    if len(names) < 2:
        return
    imgs = [Image.open(f"{root}{x}") for x in names]
    for img in imgs:
        if img.size[1] > 16000: # cannot handle 16000+
            return
        
    start, end, part, height = 0, 0, 0, 0
    while True:
        out_name = f"{root}{gname}_{int(idx):03d}{part:03d}.webp" # sss0_000000-t.ext (without tag)
        if end == len(imgs):
            merge_img(root, names[start:end], imgs[start:end], out_name)
            part = part + 1
            break
        if height + imgs[end].size[1] > 16000: # cut every 16000px
            merge_img(root, names[start:end], imgs[start:end], out_name)
            start, height, part = end, 0, part + 1
            continue
        height = height + imgs[end].size[1]
        end = end + 1

# unzip tgt, trim
def unzip_trim(path, gname):
    print(f"unzip {path}")
    name = path[:path.rfind(".")]
    os.mkdir(name)
    with zipfile.ZipFile(path, 'r') as zip_ref:
        zip_ref.extractall(name)
    lst = os.listdir(name)
    lst.sort()
    trim_series(name + "/", lst, 0, gname)
    os.remove(path)

# abspath
def abspath(path):
    path = os.path.abspath(path).replace("\\", "/")
    return path + "/" if path[-1] != "/" and os.path.isdir(path) else path

# ========== tag ==========
def main_tag(grmode):
    root = tk.Tk()
    app = Tagger(root, tagData, grmode)
    root.mainloop()

# 2-dim list of tags
tagData = [
    [f"TAG{i}-{j}" for j in range(1, 9)] for i in range(1, 9)
]

class Tagger:
    def __init__(self, root, tagData, groupMode):
        self.root = root
        self.root.title("Tagger")
        self.root.geometry("1000x800")

        self.tagData = tagData
        self.groupMode = groupMode # grouping mode (0: by order, 1: Prefix + number3, 2: Title number)
        self.folderPath = ""
        self.groups = []  # grouped files [[f1, f2], [f3]]
        self.currIdx = 0
        self.chkVars = {}

        self.setupUI()

    def setupUI(self):
        # 1. folder selection and mode config
        topFrame = ttk.Frame(self.root, padding=10)
        topFrame.pack(fill=tk.X)

        btnFolder = ttk.Button(
            topFrame, text="Select Dir", command=self.selectFolder
        )
        btnFolder.pack(side=tk.LEFT, padx=(0, 10))
        self.lblFolder = ttk.Label(
            topFrame, text="No Dir Selected", font=("맑은 고딕", 10)
        )
        self.lblFolder.pack(side=tk.LEFT, fill=tk.X, expand=True)

        ttk.Label(topFrame, text="모드:", font=("맑은 고딕", 10)).pack(
            side=tk.LEFT, padx=(10, 5)
        )
        self.comboMode = ttk.Combobox(
            topFrame,
            values=[
                "0: By Order (개별 처리)",
                "1: sss0_000 (Prefix + 숫자 앞3자리)",
                "2: title num_000 (제목 + 번호 기준)",
            ],
            state="readonly",
            width=30,
        )
        self.comboMode.current(self.groupMode)
        self.comboMode.bind("<<ComboboxSelected>>", self.onModeChange)
        self.comboMode.pack(side=tk.LEFT, padx=(0, 10))

        self.lblProgress = ttk.Label(
            topFrame, text="0 / 0", font=("맑은 고딕", 10, "bold")
        )
        self.lblProgress.pack(side=tk.RIGHT)
        ttk.Separator(self.root, orient=tk.HORIZONTAL).pack(
            fill=tk.X, padx=10, pady=5
        )

        # 2. current file info and open it
        fileFrame = ttk.Frame(self.root, padding=10)
        fileFrame.pack(fill=tk.X)

        ttk.Label(
            fileFrame, text="Current:", font=("맑은 고딕", 10, "bold")
        ).pack(side=tk.LEFT, padx=(0, 5))
        self.lblFile = ttk.Label(
            fileFrame, text="-", font=("맑은 고딕", 11), foreground="blue"
        )
        self.lblFile.pack(side=tk.LEFT, fill=tk.X, expand=True)

        btnOpen = ttk.Button(
            fileFrame, text="Open File", command=self.openFile
        )
        btnOpen.pack(side=tk.RIGHT)
        ttk.Separator(self.root, orient=tk.HORIZONTAL).pack(
            fill=tk.X, padx=10, pady=5
        )

        # 3. tag selection
        tagsFrame = ttk.Frame(self.root, padding=10)
        tagsFrame.pack(fill=tk.BOTH, expand=True)

        for catIdx, subTags in enumerate(self.tagData):
            r, c = divmod(catIdx, 4)
            grp = ttk.LabelFrame(tagsFrame, text=f"Category {catIdx + 1}", padding=5)
            grp.grid(row=r, column=c, sticky="nsew", padx=5, pady=5)
            tagsFrame.rowconfigure(r, weight=1)
            tagsFrame.columnconfigure(c, weight=1)

            for tagIdx, tagName in enumerate(subTags):
                v = tk.BooleanVar()
                self.chkVars[(catIdx, tagIdx)] = v
                chk = ttk.Checkbutton(grp, text=tagName, variable=v)
                chk.pack(anchor=tk.W, pady=1)
                
        ttk.Separator(self.root, orient=tk.HORIZONTAL).pack(fill=tk.X, padx=10, pady=5)

        # 4. operation buttons
        bottomFrame = ttk.Frame(self.root, padding=10)
        bottomFrame.pack(fill=tk.X)

        btnSkip = ttk.Button(
            bottomFrame, text="Skip This", command=self.nextFile
        )
        btnSkip.pack(side=tk.LEFT, padx=5)

        btnApply = ttk.Button(
            bottomFrame, text="Apply Tag", command=self.applyAndNext
        )
        btnApply.pack(side=tk.RIGHT, padx=5)

    def getGroupKey(self, filename):
        stem, _ = os.path.splitext(filename) # remove previous tags
        base = stem.split("-")[0]

        if self.groupMode == 0: # Mode0: Use name itself, no grouping
            return filename

        elif self.groupMode == 1: # Mode1: sss0_000 or sss0_000000 (Prefix + _number3)
            if "_" in base:
                prefix, numPart = base.split("_", 1)
                return f"{prefix}_{numPart[:3]}"
            return base

        elif self.groupMode == 2: # Mode2: title num_000 (group if same title num)
            if "_" in base:
                prefix = base.rsplit("_", 1)[0]
                return prefix
            return base

        return base

    def updateGroups(self):
        if not self.folderPath:
            return
        entries = sorted( [ f for f in os.listdir(self.folderPath) if os.path.isfile(os.path.join(self.folderPath, f)) ] )

        self.groups = []
        if self.groupMode == 0:
            self.groups = [[f] for f in entries]
        else:
            for f in entries:
                key = self.getGroupKey(f)
                if self.groups and self.getGroupKey(self.groups[-1][0]) == key:
                    self.groups[-1].append(f)
                else:
                    self.groups.append([f])

        self.currIdx = 0

        if not self.groups:
            messagebox.showinfo("Warning", "No file in selected folder")
            self.lblFile.config(text="-")
            self.lblProgress.config(text="0 / 0")
            return

        self.loadFile()

    def onModeChange(self, event=None):
        self.groupMode = self.comboMode.current()
        if self.folderPath:
            self.updateGroups()

    def resetChecks(self):
        for v in self.chkVars.values():
            v.set(False)

    def selectFolder(self):
        path = filedialog.askdirectory()
        if not path:
            return

        self.folderPath = path
        self.lblFolder.config(text=path)
        self.updateGroups()

    def loadFile(self):
        if self.currIdx < len(self.groups):
            currFiles = self.groups[self.currIdx]
            if len(currFiles) > 1:
                displayText = f"{currFiles[0]} 외 {len(currFiles)-1}개 파일"
            else:
                displayText = currFiles[0]

            self.lblFile.config(text=displayText)
            self.lblProgress.config(text=f"{self.currIdx + 1} / {len(self.groups)}")
            self.resetChecks()
        else:
            messagebox.showinfo("Complete", "Tagged all files in folder")
            self.lblFile.config(text="Task Complete")
            self.lblProgress.config(text=f"{len(self.groups)} / {len(self.groups)}")

    def openFile(self):
        if not self.groups or self.currIdx >= len(self.groups):
            return

        # open first file of group
        filePath = os.path.join(self.folderPath, self.groups[self.currIdx][0])
        try:
            if sys.platform == "win32":
                os.startfile(filePath)
            elif sys.platform == "darwin":
                subprocess.call(["open", filePath])
            else:
                subprocess.call(["xdg-open", filePath])
        except Exception as e:
            messagebox.showerror("Error", f"Cannot open file:\n{e}")

    def applyAndNext(self):
        if not self.groups or self.currIdx >= len(self.groups):
            return
        currFiles = self.groups[self.currIdx]

        selTags = []
        for catIdx, subTags in enumerate(self.tagData):
            for tagIdx, tagName in enumerate(subTags):
                if self.chkVars[(catIdx, tagIdx)].get():
                    selTags.append(tagName)

        if selTags:
            tagStr = "-".join(selTags)
            newFiles = []
            
            for fileName in currFiles:
                stem, ext = os.path.splitext(fileName)
                baseName = stem.split("-")[0] # remove previous tags (use original name)
                newFileName = f"{baseName}-{tagStr}{ext}"
                oldPath = os.path.join(self.folderPath, fileName)
                newPath = os.path.join(self.folderPath, newFileName)

                try:
                    os.rename(oldPath, newPath)
                    newFiles.append(newFileName)
                except PermissionError:
                    messagebox.showerror("Error", f"File is in use ({fileName}). Close it and retry.")
                    return
                except Exception as e:
                    messagebox.showerror("Error", f"Cannot change name ({fileName}):\n{e}")
                    return

            self.groups[self.currIdx] = newFiles
        self.nextFile()

    def nextFile(self):
        self.currIdx += 1
        self.loadFile()

# main_trim(0, "x0", r"./")
# main_tag(1)
