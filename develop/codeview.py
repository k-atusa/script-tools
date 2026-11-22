# test802 : codeview
import io
import os
import re
import zipfile
from datetime import datetime
import requests
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

# ========== configuration ==========
CODE_EXT = {
    "c", "cpp", "cs", "css", "dart", "go", "h", "hpp", "htm", "html",
    "ipynb", "java", "js", "jsx", "kt", "lua", "php", "py", "r", "rb",
    "rs", "sh", "ts", "tsx", "swift", "scala", "sql", "m"
}
DATA_EXT = {"csv", "json", "md", "txt", "yaml", "yml", "xml"}
TEXT_EXT = CODE_EXT | DATA_EXT

GITHUB_COLORS = {
    "py": "#3572A5", "c": "#555555", "cpp": "#f34b7d", "cs": "#178600",
    "css": "#563d7c", "dart": "#00B4AB", "go": "#00ADD8", "h": "#555555",
    "hpp": "#f34b7d", "ipynb": "#FF7F00", "java": "#b07219", "js": "#f1e05a",
    "jsx": "#f1e05a", "kt": "#A97BFF", "lua": "#000080", "php": "#4F5D95",
    "r": "#198CE7", "rb": "#701516", "rs": "#dea584", "sh": "#89e051",
    "ts": "#3178c6", "tsx": "#3178c6", "csv": "#237346", "htm": "#e34c26",
    "html": "#e34c26", "json": "#292929", "txt": "#b0b0b0", "md": "#083fa1",
    "swift": "#ffac45", "scala": "#c22d40", "sql": "#e38c00", "m": "#438eff",
    "yaml": "#cb171e", "yml": "#cb171e", "xml": "#0060ac"
}
DEFAULT_COLOR = "#cccccc"

EXCLUDE_DIRS = {
    ".git", "node_modules", "build", "bin", "pkg",
    "target", ".idea", ".venv", "__pycache__"
}
ENCODINGS = ("utf-8", "utf-16", "cp949")
INCLUDE_FORKS = False

GITHUB_API = "https://api.github.com"
GITHUB_WEB = "https://github.com"

CHART_FIGSIZE = (8, 5)
CHART_DPI = 200

# determine path into localdir, repo, userlink
def parseTarget(path):
    if os.path.isdir(path):
        return "local", {"rootDir": os.path.abspath(path)}

    cleanUrl = path.strip().rstrip("/")
    repoMatch = re.match(r"^(?:https?://)?(?:www\.)?github\.com/([^/\s]+)/([^/\s#?]+)", cleanUrl)
    if repoMatch:
        owner, repo = repoMatch.group(1), repoMatch.group(2)
        repo = repo[:-4] if repo.endswith(".git") else repo
        return "repo", {"owner": owner, "repo": repo}

    userMatch = re.match(r"^(?:https?://)?(?:www\.)?github\.com/([^/\s#?]+)(?:\?.*)?$", cleanUrl)
    if userMatch:
        return "user", {"user": userMatch.group(1)}

    raise ValueError(f"Unsupported or invalid path: {path}")

# build github headers with optional environment token
def getHeaders(isApi=True):
    headers = {}
    if isApi:
        headers["Accept"] = "application/vnd.github.v3+json"
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"token {token}"
    return headers

# return github color for file extension
def getColor(ext):
    return GITHUB_COLORS.get(ext, DEFAULT_COLOR)

# format byte size
def formatBytes(size):
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MiB"
    if size >= 1024:
        return f"{size / 1024:.1f} KiB"
    return f"{size} B"

# normalize name to safe filenames
def sanitizeName(name):
    cleaned = re.sub(r'[<>:"/\\|?*\s]+', "_", name).strip("._")
    return cleaned or "output"

# decode text bytes using fallback encodings
def decodeText(rawBytes):
    if b"\x00" in rawBytes and not rawBytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        return None
    for enc in ENCODINGS:
        try:
            return rawBytes.decode(enc)
        except Exception:
            pass
    return None

# construct unified file metadata dictionary
def buildFileItem(relPath, rawBytes):
    fileName = relPath.rsplit("/", 1)[-1]
    ext = fileName.rsplit(".", 1)[-1].lower() if "." in fileName else ""
    size = len(rawBytes)

    if ext in TEXT_EXT:
        text = decodeText(rawBytes)
        if text is not None:
            return {"path": relPath, "ext": ext, "size": size, "text": text, "isText": True}

    return {"path": relPath, "ext": ext, "size": size, "text": "", "isText": False}

# aggregate code lines, sizes, and file counts from items
def analyzeFiles(items):
    linesByCode = {e: 0 for e in CODE_EXT}
    bytesByCode = {e: 0 for e in CODE_EXT}
    countByExt = {e: 0 for e in TEXT_EXT}
    bytesByExt = {e: 0 for e in TEXT_EXT}

    # iterate through items and accumulate metrics
    for item in items:
        ext = item["ext"]
        if ext in TEXT_EXT:
            countByExt[ext] += 1
            bytesByExt[ext] += item["size"]
            if ext in CODE_EXT:
                bytesByCode[ext] += item["size"]
                if item["isText"]:
                    cleanText = item["text"].replace("\r\n", "\n").replace("\r", "\n")
                    linesByCode[ext] += sum(1 for _ in io.StringIO(cleanText))

    return {"linesByCode": linesByCode, "bytesByCode": bytesByCode, "countByExt": countByExt, "bytesByExt": bytesByExt}

# sort file items by directory tree hierarchy
def sortTreePaths(items):
    return sorted(items, key=lambda item: tuple(part.lower() for part in item["path"].split("/")))

# collect files from local directory
def collectLocal(rootDir):
    items = []
    for root, dirs, files in os.walk(rootDir):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for file in files:
            fullPath = os.path.join(root, file)
            relPath = os.path.relpath(fullPath, rootDir).replace("\\", "/")
            try:
                with open(fullPath, "rb") as f:
                    items.append(buildFileItem(relPath, f.read()))
            except Exception:
                pass
    return sortTreePaths(items)

# download repo-zip and extract files
def downloadRepoFiles(owner, repo, branch=None):
    urls = []
    if branch:
        urls.append(f"{GITHUB_WEB}/{owner}/{repo}/archive/refs/heads/{branch}.zip")
    urls.append(f"{GITHUB_WEB}/{owner}/{repo}/archive/HEAD.zip")

    # download zip
    res = None
    for zipUrl in urls:
        resp = requests.get(zipUrl, headers=getHeaders(isApi=False), timeout=60)
        if resp.status_code == 200:
            res = resp
            break

    # fallback to default branch if HEAD fails
    if res is None:
        meta = fetchRepoMeta(owner, repo)
        if meta and meta.get("defaultBranch"):
            fallbackUrl = f"{GITHUB_WEB}/{owner}/{repo}/archive/refs/heads/{meta['defaultBranch']}.zip"
            resp = requests.get(fallbackUrl, headers=getHeaders(isApi=False), timeout=60)
            if resp.status_code == 200:
                res = resp

    if res is None:
        print(f"[!] Failed to download archive for {owner}/{repo}")
        return []

    # extract files from zip
    items = []
    with zipfile.ZipFile(io.BytesIO(res.content)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            parts = info.filename.split("/", 1)
            if len(parts) < 2 or not parts[1]:
                continue
            relPath = parts[1]
            pathParts = relPath.split("/")
            if any(part in EXCLUDE_DIRS for part in pathParts[:-1]):
                continue
            items.append(buildFileItem(relPath, zf.read(info.filename)))

    return sortTreePaths(items)

# fetch single repo metadata
def fetchRepoMeta(owner, repo):
    baseUrl = f"{GITHUB_API}/repos/{owner}/{repo}"
    headers = getHeaders(isApi=True)
    res = requests.get(baseUrl, headers=headers, timeout=15)
    if res.status_code != 200:
        return None

    # parse metadata and contributors
    data = res.json()
    contRes = requests.get(f"{baseUrl}/contributors?per_page=5", headers=headers, timeout=15)
    contributors = [c["login"] for c in contRes.json()] if contRes.status_code == 200 else []
    createdAt = datetime.strptime(data["created_at"], "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%d %H:%M")
    pushedAt = datetime.strptime(data["pushed_at"], "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%d %H:%M")

    return {
        "name": data.get("name"),
        "fullName": data.get("full_name"),
        "desc": data.get("description") or "N/A",
        "stars": data.get("stargazers_count", 0),
        "forks": data.get("forks_count", 0),
        "subscribers": data.get("subscribers_count", 0),
        "openIssues": data.get("open_issues_count", 0),
        "sizeMb": data.get("size", 0) / 1024,
        "defaultBranch": data.get("default_branch"),
        "createdAt": createdAt,
        "pushedAt": pushedAt,
        "contributors": contributors
    }

# fetch public repositories list from github user
def fetchUserRepos(user):
    headers = getHeaders(isApi=True)
    repos = []
    page = 1

    # loop through paginated results
    while True:
        url = f"{GITHUB_API}/users/{user}/repos?per_page=100&page={page}"
        res = requests.get(url, headers=headers, timeout=15)
        if res.status_code != 200:
            print(f"[!] Failed to fetch repos for {user}: HTTP {res.status_code}")
            return []
        pageData = res.json()
        if not pageData:
            break
        repos.extend(pageData)
        page += 1

    # filter out forks if not included
    if INCLUDE_FORKS:
        return repos
    return [r for r in repos if not r.get("fork")]

# make merged text code
def buildMergedText(projectName, items):
    sortedItems = sortTreePaths(items)
    bodyBlocks = []
    blockCounts = []

    # create header and content
    for item in sortedItems:
        relPath = item["path"]
        if item["isText"]:
            cleanText = item["text"].replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
            if cleanText:
                block = f"==================== {relPath} ====================\n{cleanText}\n\n"
            else:
                block = f"==================== {relPath} ====================\n\n"
        else:
            block = f"==================== {relPath} ====================\n(non-code, skipped)\n\n"
        bodyBlocks.append(block)
        blockCounts.append(block.count("\n"))

    # create legend with line numbers
    currentLine = len(sortedItems) + 4
    legendLines = []
    for item, lineCount in zip(sortedItems, blockCounts):
        tag = f"L{currentLine}" if item["isText"] else f"L{currentLine}, non-code"
        legendLines.append(f"{item['path']} ({tag})")
        currentLine += lineCount

    # create final text with title
    header = f"Merged Codes of [{projectName}]\n\n" + "\n".join(legendLines) + "\n\n"
    return header + "".join(bodyBlocks)

# write merged text output to normalized file
def writeMergedFile(projectName, items, outDir="."):
    safeName = sanitizeName(projectName)
    outPath = os.path.join(outDir, f"merged_{safeName}.txt")
    mergedText = buildMergedText(projectName, items)
    with open(outPath, "w", encoding="utf-8", newline="\n") as f:
        f.write(mergedText)
    print(f"[+] Saved: {outPath} ({len(items)} files)")
    return outPath

# draw single horizontal barplot
def drawBarCell(ax, dataDict, title, unitText):
    filtered = {k: v for k, v in dataDict.items() if v > 0}
    ax.set_title(title, pad=10, fontsize=11, fontweight="bold")
    ax.axis("off")
    if not filtered:
        ax.text(0.5, 0.5, "No data available", ha="center", va="center", color="#888888", fontsize=8)
        return

    # sort value
    sortedData = sorted(filtered.items(), key=lambda x: x[1], reverse=True)
    total = sum(filtered.values())
    leftPos = 0
    legendItems = []

    # draw horizontal bars and legend
    for ext, val in sortedData:
        color = getColor(ext)
        pct = (val / total) * 100
        ax.barh(0, val, left=leftPos, color=color, height=0.22)
        leftPos += val

        displayVal = formatBytes(val) if "Byte" in unitText else f"{val:,} {unitText}"
        label = f"{ext} {pct:.1f}% ({displayVal})"
        legendItems.append(mpatches.Patch(color=color, label=label))

    # set axis limits and legend
    ax.set_xlim(0, total)
    ax.set_ylim(-0.85, 0.45)
    ax.legend(
        handles=legendItems,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.36),
        ncol=min(3, len(legendItems)),
        frameon=False,
        fontsize=6,
        columnspacing=1.0,
        labelspacing=0.3,
        handlelength=1.0,
        handletextpad=0.35
    )

# render 2x2 figure
def drawStatsGrid(statsData, mainTitle):
    fig, axes = plt.subplots(2, 2, figsize=CHART_FIGSIZE, dpi=CHART_DPI)
    fig.suptitle(mainTitle, fontsize=10, fontweight="bold", y=0.98)

    drawBarCell(axes[0, 0], statsData["linesByCode"], "Lines of Code by Language", "Lines")
    drawBarCell(axes[0, 1], statsData["bytesByCode"], "Code Size by Language", "Bytes")
    drawBarCell(axes[1, 0], statsData["countByExt"], "File Count by Extension", "Files")
    drawBarCell(axes[1, 1], statsData["bytesByExt"], "Total Size by Extension", "Bytes")

    plt.subplots_adjust(left=0.04, right=0.96, top=0.88, bottom=0.06, hspace=0.55, wspace=0.12)
    plt.show()

# print repo metadata summary
def printRepoSummary(meta):
    if not meta:
        print("[!] Failed to fetch repository metadata.")
        return

    print("=" * 50)
    print(f"Repo  : {meta['fullName']}")
    print(f"Desc  : {meta['desc']}")
    print(f"Stats : {meta['stars']} Stars | {meta['forks']} Forks | {meta['subscribers']} Subs | {meta['openIssues']} Issues")
    print(f"Size  : {meta['sizeMb']:.2f} MB")
    print(f"Dates : Created {meta['createdAt']} | Pushed {meta['pushedAt']}")
    print(f"Contr.: {', '.join(meta['contributors']) if meta['contributors'] else 'N/A'}")

# print repo code summary
def printCodeSummary(label, statsData):
    totalLines = sum(statsData["linesByCode"].values())
    totalCodeBytes = sum(statsData["bytesByCode"].values())
    totalFiles = sum(statsData["countByExt"].values())
    totalBytes = sum(statsData["bytesByExt"].values())

    print("=" * 50)
    print(f"Target     : {label}")
    print(f"Code Lines : {totalLines:,} lines ({formatBytes(totalCodeBytes)})")
    print(f"All Files  : {totalFiles:,} files ({formatBytes(totalBytes)})")

# execute merge workflow
def runMerge(targetType, targetInfo, outDir="."):
    if targetType == "local":
        rootDir = targetInfo["rootDir"]
        projectName = os.path.basename(rootDir) or "local"
        items = collectLocal(rootDir)
        writeMergedFile(projectName, items, outDir)

    elif targetType == "repo":
        owner, repo = targetInfo["owner"], targetInfo["repo"]
        items = downloadRepoFiles(owner, repo)
        writeMergedFile(repo, items, outDir)

    elif targetType == "user":
        user = targetInfo["user"]
        repos = fetchUserRepos(user)
        if not repos:
            print(f"[-] No repositories found for {user}.")
            return
        for repoObj in repos:
            repoName = repoObj["name"]
            branch = repoObj.get("default_branch")
            items = downloadRepoFiles(user, repoName, branch)
            writeMergedFile(repoName, items, outDir)

# execute stats workflow
def runStats(targetType, targetInfo):
    if targetType == "local":
        rootDir = targetInfo["rootDir"]
        projectName = os.path.basename(rootDir) or "local"
        items = collectLocal(rootDir)
        statsData = analyzeFiles(items)
        printCodeSummary(projectName, statsData)
        drawStatsGrid(statsData, f"Code Statistics: {projectName}")

    elif targetType == "repo":
        owner, repo = targetInfo["owner"], targetInfo["repo"]
        meta = fetchRepoMeta(owner, repo)
        printRepoSummary(meta)
        branch = meta["defaultBranch"] if meta else None
        items = downloadRepoFiles(owner, repo, branch)
        statsData = analyzeFiles(items)
        printCodeSummary(f"{owner}/{repo}", statsData)
        drawStatsGrid(statsData, f"Code Statistics: {owner}/{repo}")

    elif targetType == "user":
        user = targetInfo["user"]
        repos = fetchUserRepos(user)
        if not repos:
            print(f"[-] No repositories found for {user}.")
            return

        # aggregate all user repos
        allItems = []
        for repoObj in repos:
            repoName = repoObj["name"]
            meta = fetchRepoMeta(user, repoName)
            printRepoSummary(meta)
            branch = meta["defaultBranch"] if meta else repoObj.get("default_branch")
            allItems.extend(downloadRepoFiles(user, repoName, branch))

        statsData = analyzeFiles(allItems)
        printCodeSummary(f"{user} ({len(repos)} repos)", statsData)
        drawStatsGrid(statsData, f"Code Statistics: {user} ({len(repos)} repos)")

# local/user/repo and merge/stats
def main(path, method):
    targetType, targetInfo = parseTarget(path)
    action = method.strip().lower()
    if action == "merge":
        runMerge(targetType, targetInfo)
    elif action == "stats":
        runStats(targetType, targetInfo)
    else:
        raise ValueError(f"Unsupported method: {method}. Expected 'merge' or 'stats'.")
