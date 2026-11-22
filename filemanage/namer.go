// test779 : file namer
// !! may be detected as ransomware when changing too many file names !!
package main

import (
	"bufio"
	"flag"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strings"
	"sync"
	"unicode"
)

// go mod init example.com
// go mod tidy
// go build -ldflags="-s -w" -trimpath namer.go

// status of single file
type File struct {
	Path  string
	Title string
	Norm  string
}

// feature of single file
type Feat struct {
	Chars    map[string]float64
	CharMass float64
	Words    map[string]float64
	WordMass float64
	Runes    []rune
	RuneMass float64
	Weights  []float64
}

// single group
type Group struct {
	IDs []int
	Rep int
	Min float64
	Avg float64
}

// priority heap of groups to join
type GroupHeap struct {
	Score []float64
	Left  []int
	Right []int
}

func (h *GroupHeap) Len() int { return len(h.Score) }

func (h *GroupHeap) Less(i int, j int) bool {
	if h.Score[i] != h.Score[j] {
		return h.Score[i] > h.Score[j]
	}
	if h.Left[i] != h.Left[j] {
		return h.Left[i] < h.Left[j]
	}
	return h.Right[i] < h.Right[j]
}

func (h *GroupHeap) Swap(i int, j int) {
	score := h.Score[i]
	left := h.Left[i]
	right := h.Right[i]
	h.Score[i] = h.Score[j]
	h.Left[i] = h.Left[j]
	h.Right[i] = h.Right[j]
	h.Score[j] = score
	h.Left[j] = left
	h.Right[j] = right
}

func (h *GroupHeap) Push(score float64, left int, right int) {
	h.Score = append(h.Score, score)
	h.Left = append(h.Left, left)
	h.Right = append(h.Right, right)
	child := h.Len() - 1

	// sift up
	for child > 0 {
		parent := (child - 1) / 2
		if !h.Less(child, parent) {
			break
		}
		h.Swap(child, parent)
		child = parent
	}
}

func (h *GroupHeap) Pop() (float64, int, int) {
	// save root value
	score := h.Score[0]
	left := h.Left[0]
	right := h.Right[0]
	last := h.Len() - 1

	// move last element to root and remove last element
	h.Swap(0, last)
	h.Score = h.Score[:last]
	h.Left = h.Left[:last]
	h.Right = h.Right[:last]

	// sift down
	parent := 0
	for {
		leftChild := parent*2 + 1
		if leftChild >= h.Len() {
			break
		}

		// find smallest child
		bestChild := leftChild
		rightChild := leftChild + 1
		if rightChild < h.Len() && h.Less(rightChild, leftChild) {
			bestChild = rightChild
		}
		if !h.Less(bestChild, parent) {
			break
		}

		// make parent as smallest child
		h.Swap(parent, bestChild)
		parent = bestChild
	}
	return score, left, right
}

// clustering result
type Result struct {
	Groups   []Group
	Families int
	Singles  []int
}

// normalize string to unicode rune
func normalize(s string) string {
	var b strings.Builder
	space := false
	for _, r := range s {
		if unicode.IsLetter(r) || unicode.IsNumber(r) || unicode.IsMark(r) || unicode.IsSymbol(r) {
			if space && b.Len() > 0 {
				b.WriteByte(' ')
			}
			b.WriteRune(unicode.ToLower(r))
			space = false
		} else {
			space = true
		}
	}
	return strings.TrimSpace(b.String())
}

// load file list inside folder
func loadDir(dir string) ([]File, error) {
	info, err := os.Stat(dir)
	if err != nil {
		return nil, err
	}
	if !info.IsDir() {
		return nil, fmt.Errorf("%s is not a directory", dir)
	}
	var out []File
	err = filepath.WalkDir(dir, func(path string, ent os.DirEntry, walkErr error) error {
		// check if not a file
		if walkErr != nil {
			return walkErr
		}
		if path == dir {
			return nil
		}
		if ent.IsDir() || ent.Type()&os.ModeSymlink != 0 {
			return nil
		}
		info, err := ent.Info()
		if err != nil {
			return err
		}
		if !info.Mode().IsRegular() {
			return nil
		}

		// get path, name, normalized name
		name := strings.TrimSuffix(ent.Name(), filepath.Ext(ent.Name()))
		norm := normalize(name)
		if norm == "" {
			norm = strings.ToLower(strings.TrimSpace(name))
		}
		rel, err := filepath.Rel(dir, path)
		if err != nil {
			return err
		}
		out = append(out, File{Path: rel, Title: name, Norm: norm})
		return nil
	})
	if err != nil {
		return nil, err
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Path < out[j].Path })
	return out, nil
}

// convert title to valid folder name
func folderName(title string) string {
	s := strings.TrimSpace(title)
	var b strings.Builder

	// trim invalid runes
	for _, r := range s {
		if r < 32 || strings.ContainsRune(`<>:"/\\|?*`, r) {
			b.WriteRune('_')
		} else {
			b.WriteRune(r)
		}
	}
	s = strings.TrimRight(b.String(), ". ")
	if s == "" {
		s = "untitled"
	}

	// check reserved Windows device names
	upper := strings.ToUpper(s)
	if upper == "CON" || upper == "PRN" || upper == "AUX" || upper == "NUL" || (len(upper) == 4 && (strings.HasPrefix(upper, "COM") || strings.HasPrefix(upper, "LPT")) && upper[3] >= '1' && upper[3] <= '9') {
		s = "_" + s
	}

	// limit folder name length
	if len([]rune(s)) > 100 {
		r := []rune(s)
		s = string(r[:100])
	}
	return s
}

// organize files into folders
func organize(root string, files []File, groups []Group) error {
	var srcs []string
	var dirs []string
	var names []string

	used := make(map[string]bool)
	destDirs := make(map[string]bool)
	sourceDirs := make(map[string]bool)

	// add files and folder move record
	add := func(ids []int, title string) {
		name := folderName(title)
		key := strings.ToLower(name)

		// check folder name already exists
		if used[key] {
			for n := 2; ; n++ {
				candidate := fmt.Sprintf("%s (%d)", name, n)
				k := strings.ToLower(candidate)
				if !used[k] {
					name = candidate
					key = k
					break
				}
			}
		}
		used[key] = true

		dir := filepath.Join(root, name)
		destDirs[filepath.Clean(dir)] = true

		// record files to move
		for _, id := range ids {
			src := filepath.Join(root, files[id].Path)
			srcs = append(srcs, src)
			dirs = append(dirs, dir)
			names = append(names, filepath.Base(files[id].Path))

			// add candidate to erase
			for parent := filepath.Dir(src); parent != root && parent != filepath.Dir(parent); parent = filepath.Dir(parent) {
				sourceDirs[filepath.Clean(parent)] = true
			}
		}
	}

	// add grouped files
	for _, group := range groups {
		add(group.IDs, strings.TrimSpace(files[group.Rep].Title))
	}

	// identify grouped files
	grouped := make(map[int]bool)
	for _, group := range groups {
		for _, id := range group.IDs {
			grouped[id] = true
		}
	}

	// add single files
	for id, f := range files {
		if !grouped[id] {
			add([]int{id}, strings.TrimSpace(f.Title))
		}
	}

	// move files
	for i := range srcs {
		dest := filepath.Join(dirs[i], names[i])

		// skip when source and destination are the same
		srcClean := filepath.Clean(srcs[i])
		destClean := filepath.Clean(dest)
		if srcClean == destClean || (runtime.GOOS == "windows" && strings.EqualFold(srcClean, destClean)) {
			continue
		}

		if err := os.MkdirAll(dirs[i], 0755); err != nil {
			return fmt.Errorf("folder creation failed %s: %w", dirs[i], err)
		}

		// resolve destination filename collision
		if _, err := os.Lstat(dest); err == nil {
			dir := filepath.Dir(dest)
			name := filepath.Base(dest)
			ext := filepath.Ext(name)
			stem := strings.TrimSuffix(name, ext)

			for n := 2; ; n++ {
				candidate := filepath.Join(dir, fmt.Sprintf("%s (%d)%s", stem, n, ext))
				_, err := os.Lstat(candidate)
				if os.IsNotExist(err) {
					dest = candidate
					break
				}
				if err != nil {
					return err
				}
			}
		} else if !os.IsNotExist(err) {
			return err
		}

		// rename file
		if err := os.Rename(srcs[i], dest); err != nil {
			return fmt.Errorf("file move failed %s -> %s: %w", srcs[i], dest, err)
		}
	}

	// remove empty source directories
	var dirsToRemove []string
	for dir := range sourceDirs {
		if !destDirs[dir] {
			dirsToRemove = append(dirsToRemove, dir)
		}
	}
	sort.Slice(dirsToRemove, func(i int, j int) bool {
		return strings.Count(dirsToRemove[i], string(os.PathSeparator)) > strings.Count(dirsToRemove[j], string(os.PathSeparator))
	})
	for _, dir := range dirsToRemove {
		os.Remove(dir) // only empty folder will be removed
	}
	return nil
}

// write clustering results to test.txt file
func writeTest(path string, root string, files []File, res Result, minth float64, avgth float64, dup float64, condition string) error {
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	defer f.Close()
	w := bufio.NewWriter(f)

	// write summary
	fmt.Fprintf(w, "Target: %s\n", root)
	fmt.Fprintf(w, "Condition: %s (minth=%.4f avgth=%.4f dup=%.4f)\n", condition, minth, avgth, dup)
	fmt.Fprintf(w, "Counts: Total=%d Family=%d Group=%d GroupedFile=%d SingleFile=%d\n", len(files), res.Families, len(res.Groups), countGrouped(res.Groups), len(res.Singles))
	fmt.Fprintln(w, "========================================")

	// write each group
	for i, group := range res.Groups {
		name := strings.TrimSpace(files[group.Rep].Title)
		fmt.Fprintf(w, "[%d] Count=%d Title=%q min=%.3f avg=%.3f\n", i+1, len(group.IDs), name, group.Min, group.Avg)
		for _, id := range group.IDs {
			fmt.Fprintf(w, "  %s\n", files[id].Path)
		}
	}
	return w.Flush()
}

// check if string is number only
func isNumber(s string) bool {
	seen := false
	for _, r := range s {
		if unicode.IsSpace(r) {
			continue
		}
		seen = true
		if !unicode.IsNumber(r) {
			return false
		}
	}
	return seen
}

// inverse document frequency
func idf(total int, df int) float64 {
	return math.Log1p((float64(total-df) + 0.5) / (float64(df) + 0.5))
}

// clamp value between 0 and 1
func clamp(v float64) float64 {
	if v < 0 {
		return 0
	}
	if v > 1 {
		return 1
	}
	return v
}

// vector L2 norm
func norm(v map[string]float64) float64 {
	sum := 0.0
	for _, x := range v {
		sum += x * x
	}
	return math.Sqrt(sum)
}

// cosine similarity of normalized vectors
func cosine(a map[string]float64, b map[string]float64) float64 {
	if len(a) > len(b) {
		temp := a
		a = b
		b = temp
	}
	dot := 0.0
	for k, v := range a {
		dot += v * b[k]
	}
	return clamp(dot)
}

// feature containment similarity
func containment(a map[string]float64, b map[string]float64, ma float64, mb float64) float64 {
	if ma <= 0 || mb <= 0 {
		return 0
	}

	// sum of features
	sumA := 0.0
	sumB := 0.0
	for _, v := range a {
		sumA += v
	}
	for _, v := range b {
		sumB += v
	}
	if sumA <= 0 || sumB <= 0 {
		return 0
	}

	// restore original vector scale
	scaleA := ma / sumA
	scaleB := mb / sumB
	if len(a) > len(b) {
		tv := a
		ts := scaleA
		a = b
		scaleA = scaleB
		b = tv
		scaleB = ts
	}

	// shared feature is minimun of each feature
	shared := 0.0
	for k, v := range a {
		if x, ok := b[k]; ok {
			shared += math.Min(v*scaleA, x*scaleB)
		}
	}
	return clamp(shared / math.Min(ma, mb))
}

// weighted longest common subsequence similarity
func sequence(a Feat, b Feat) float64 {
	if len(a.Runes) == 0 || len(b.Runes) == 0 ||
		a.RuneMass <= 0 || b.RuneMass <= 0 {
		return 0
	}
	if len(a.Runes) < len(b.Runes) {
		temp := a
		a = b
		b = temp
	}

	prev := make([]float64, len(b.Runes)+1)
	curr := make([]float64, len(b.Runes)+1)

	// iterate whole runes
	for i, ra := range a.Runes {
		for j, rb := range b.Runes {
			if ra == rb && !unicode.IsSpace(ra) { // rune match
				v := prev[j] + math.Min(a.Weights[i], b.Weights[j]) // add weight

				if v < curr[j] { // runeA.runeB < no runeB
					v = curr[j]
				}
				if v < prev[j+1] { // runeA.runeB < no runeA
					v = prev[j+1]
				}

				curr[j+1] = v
			} else if prev[j+1] > curr[j] { // match[:N-1] > match[:N]
				curr[j+1] = prev[j+1]
			} else { // no match
				curr[j+1] = curr[j]
			}
		}

		temp := prev
		prev = curr
		curr = temp
		clear(curr)
	}
	return clamp(prev[len(b.Runes)] / math.Min(a.RuneMass, b.RuneMass))
}

// weighted longest common substring similarity
func longestRun(a Feat, b Feat) float64 {
	if len(a.Runes) == 0 || len(b.Runes) == 0 ||
		a.RuneMass <= 0 || b.RuneMass <= 0 {
		return 0
	}
	if len(a.Runes) < len(b.Runes) {
		temp := a
		a = b
		b = temp
	}

	prev := make([]float64, len(b.Runes)+1)
	curr := make([]float64, len(b.Runes)+1)

	// iterate whole runes
	best := 0.0
	for i, ra := range a.Runes {
		for j, rb := range b.Runes {
			if ra == rb && !unicode.IsSpace(ra) {
				curr[j+1] = prev[j] + math.Min(a.Weights[i], b.Weights[j]) // add weight

				if curr[j+1] > best { // update best match
					best = curr[j+1]
				}
			} else {
				curr[j+1] = 0
			}
		}

		temp := prev
		prev = curr
		curr = temp
		clear(curr)
	}
	return clamp(best / math.Min(a.RuneMass, b.RuneMass))
}

// calculate combined similarity
func compare(a Feat, b Feat) float64 {
	// fast comparation
	cc := cosine(a.Chars, b.Chars)
	wc := cosine(a.Words, b.Words)
	co := containment(a.Chars, b.Chars, a.CharMass, b.CharMass)
	seq := 0.0
	run := 0.0

	// skip expensive sequence calculations when similarity is low
	if cc >= 0.045 || wc >= 0.08 || co >= 0.08 {
		seq = sequence(a, b)
		run = longestRun(a, b)
	}

	// weight determined empirically
	return clamp(0.43*cc + 0.14*wc + 0.17*co + 0.18*seq + 0.08*run)
}

// extract string n-grams and word features
func rawFeatures(s string) (map[string]float64, map[string]float64) {
	// N-gram split
	chars := make(map[string]float64)
	runes := []rune(s)
	for n := 2; n <= 6; n++ {
		for i := 0; i+n <= len(runes); i++ {
			g := string(runes[i : i+n])
			if strings.TrimSpace(g) != "" {
				chars[fmt.Sprintf("c%d:%s", n, g)]++ // c{N}:{substr}
			}
		}
	}

	// space tokenize
	words := make(map[string]float64)
	tokens := strings.Fields(s)
	for _, w := range tokens {
		words["w:"+w]++ // w:{token}
	}
	for i := 0; i+1 < len(tokens); i++ {
		words["b:"+tokens[i]+" "+tokens[i+1]]++ // b:{token} {token}
	}
	return chars, words
}

// create weighted features of files
func makeFeatures(files []File, family []int) []Feat {
	// when not initialized, each file is independent document
	n := len(files)
	if len(family) != n {
		family = make([]int, n)
		for i := range family {
			family[i] = i
		}
	}

	rawC := make([]map[string]float64, n)
	rawW := make([]map[string]float64, n)
	charDF := make(map[string]int)
	wordDF := make(map[string]int)
	runeDF := make(map[rune]int)
	seenC := make(map[int]map[string]bool)
	seenW := make(map[int]map[string]bool)
	seenR := make(map[int]map[rune]bool)

	// calculate document frequency by family
	for i, f := range files {
		rawC[i], rawW[i] = rawFeatures(f.Norm)
		id := family[i]

		// make entry for this family
		if seenC[id] == nil {
			seenC[id] = make(map[string]bool)
			seenW[id] = make(map[string]bool)
			seenR[id] = make(map[rune]bool)
		}

		// make entry for n-gram, token, rune
		for k := range rawC[i] {
			if !seenC[id][k] {
				seenC[id][k] = true
				charDF[k]++
			}
		}
		for k := range rawW[i] {
			if !seenW[id][k] {
				seenW[id][k] = true
				wordDF[k]++
			}
		}
		for _, r := range f.Norm {
			if !unicode.IsSpace(r) && !seenR[id][r] {
				seenR[id][r] = true
				runeDF[r]++
			}
		}
	}

	// calculate weighted features
	docs := len(seenC)
	out := make([]Feat, n)
	for i, f := range files {
		chars := make(map[string]float64, len(rawC[i]))
		charMass := 0.0

		for k, tf := range rawC[i] {
			// parse n-gram size
			p := strings.IndexByte(k, ':')
			ng := 2
			if p > 1 {
				fmt.Sscanf(k[1:p], "%d", &ng)
			}

			// scale = 0.65 + 0.12*(N-2), *0.35 if number
			scale := 0.65 + 0.12*float64(ng-2)
			if isNumber(k[p+1:]) {
				scale *= 0.35
			}

			// calculate weighted TF-IDF
			v := scale * (1 + math.Log(tf)) * idf(docs, charDF[k])
			if v > 0 {
				chars[k] = v
				charMass += v
			}
		}

		words := make(map[string]float64, len(rawW[i]))
		wordMass := 0.0
		for k, tf := range rawW[i] {
			// scale = 0.82 if single, 1 if binary token
			scale := 0.82
			if strings.HasPrefix(k, "b:") {
				scale = 1
			}

			// *0.35 if number
			v := strings.TrimPrefix(strings.TrimPrefix(k, "w:"), "b:")
			if isNumber(v) {
				scale *= 0.35
			}

			// calculate weighted TF-IDF
			weight := scale * (1 + math.Log(tf)) * idf(docs, wordDF[k])
			if weight > 0 {
				words[k] = weight
				wordMass += weight
			}
		}

		// normalize feature vectors (set vector size 1)
		cn := norm(chars)
		wn := norm(words)
		if cn > 0 {
			for k, v := range chars {
				chars[k] = v / cn
			}
		}
		if wn > 0 {
			for k, v := range words {
				words[k] = v / wn
			}
		}

		// calculate rune weights
		runes := []rune(f.Norm)
		weights := make([]float64, len(runes))
		runeMass := 0.0
		for j, r := range runes {
			// IDF of rune
			if unicode.IsSpace(r) {
				continue
			}
			v := idf(docs, runeDF[r])

			// *0.15 if number
			if unicode.IsNumber(r) {
				v *= 0.15
			}
			weights[j] = v
			runeMass += v
		}

		out[i] = Feat{
			Chars:    chars,
			CharMass: charMass,
			Words:    words,
			WordMass: wordMass,
			Runes:    runes,
			RuneMass: runeMass,
			Weights:  weights,
		}
	}
	return out
}

// create similarity matrix of features
func makeMatrix(features []Feat) [][]float64 {
	n := len(features)
	matrix := make([][]float64, n)

	// initialize matrix
	for i := range matrix {
		matrix[i] = make([]float64, n)
		matrix[i][i] = 1
	}
	if n < 2 {
		return matrix
	}

	// set worker count
	workers := runtime.GOMAXPROCS(0)
	if workers > n {
		workers = n
	}
	jobs := make(chan int)
	var wg sync.WaitGroup

	// calculate similarity in parallel
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range jobs {
				for j := i + 1; j < n; j++ {
					score := compare(features[i], features[j])
					matrix[i][j] = score
					matrix[j][i] = score // matrix is symetric
				}
			}
		}()
	}

	// distribute rows
	for i := 0; i < n; i++ {
		jobs <- i
	}
	close(jobs)
	wg.Wait()
	return matrix
}

// summarize group similarity
func summarize(ids []int, scores [][]float64) Group {
	g := Group{
		IDs: append([]int(nil), ids...),
		Rep: ids[0],
		Min: 1,
	}
	best := -1.0
	total := 0.0
	count := 0

	// calculate mean and min
	for _, a := range ids {
		mean := 0.0
		for _, b := range ids {
			if a == b {
				continue
			}
			v := scores[a][b]
			mean += v
			if a < b { // use only upper triangle
				total += v
				count++
				if v < g.Min {
					g.Min = v
				}
			}
		}
		mean /= float64(len(ids) - 1)
		if mean > best {
			best = mean
			g.Rep = a // representation index is best mean
		}
	}

	// calculate average
	if count > 0 {
		g.Avg = total / float64(count)
	}
	sort.Ints(g.IDs)
	return g
}

// cluster files by similarity
func cluster(scores [][]float64, minth float64, avgth float64) ([]Group, []int) {
	n := len(scores)
	if n == 0 {
		return nil, nil
	}

	capN := 2*n - 1 // max number of groups that could made
	avg := make([][]float64, capN)
	low := make([][]float64, capN)
	active := make([]bool, capN)
	size := make([]int, capN)
	members := make([][]int, capN)

	// initialize matrices
	for i := 0; i < capN; i++ {
		avg[i] = make([]float64, capN)
		low[i] = make([]float64, capN)
	}

	// each file became single group
	for i := 0; i < n; i++ {
		active[i] = true
		size[i] = 1
		members[i] = []int{i}
		for j := 0; j < n; j++ {
			avg[i][j] = scores[i][j]
			low[i][j] = scores[i][j]
		}
	}

	// initialize priority heap
	q := &GroupHeap{}
	for i := 0; i < n; i++ {
		for j := i + 1; j < n; j++ {
			if avg[i][j] >= avgth && low[i][j] >= minth {
				q.Push(avg[i][j], i, j)
			}
		}
	}

	// merge groups
	next := n
	for q.Len() > 0 {
		// get pair, check validity
		_, a, b := q.Pop()
		if !active[a] || !active[b] || avg[a][b] < avgth || low[a][b] < minth {
			continue
		}

		// inactive this two, make new one
		id := next
		next++
		active[a] = false
		active[b] = false
		active[id] = true

		// merge group
		size[id] = size[a] + size[b]
		members[id] = append(append([]int(nil), members[a]...), members[b]...)

		// update similarities with remaining active groups
		for c := 0; c < id; c++ {
			if !active[c] {
				continue
			}

			v := (float64(size[a])*avg[a][c] + float64(size[b])*avg[b][c]) / float64(size[id]) // average sim
			mn := low[a][c]
			if low[b][c] < mn {
				mn = low[b][c] // lowest sim
			}

			// push generated group
			avg[id][c] = v
			avg[c][id] = v
			low[id][c] = mn
			low[c][id] = mn
			if v >= avgth && mn >= minth {
				q.Push(v, c, id)
			}
		}
	}

	var groups []Group
	var singles []int

	// collect active groups
	for id := 0; id < next; id++ {
		if !active[id] {
			continue
		}
		if len(members[id]) < 2 { // single
			singles = append(singles, members[id]...)
			continue
		}
		groups = append(groups, summarize(members[id], scores))
	}

	// sort groups
	sort.Slice(groups, func(i int, j int) bool {
		if len(groups[i].IDs) != len(groups[j].IDs) {
			return len(groups[i].IDs) > len(groups[j].IDs)
		}
		if groups[i].Avg != groups[j].Avg {
			return groups[i].Avg > groups[j].Avg
		}
		return groups[i].Rep < groups[j].Rep
	})
	sort.Ints(singles)
	return groups, singles
}

// create family IDs (files considered as same content)
func makeFamilies(matrix [][]float64, threshold float64) []int {
	groups, singles := cluster(matrix, threshold, threshold)
	ids := make([]int, len(matrix))
	next := 0

	// assign same family id to grouped files
	for _, group := range groups {
		for _, id := range group.IDs {
			ids[id] = next
		}
		next++
	}

	// assign unique family id to each single file
	for _, id := range singles {
		ids[id] = next
		next++
	}
	return ids
}

// count unique families
func countFamilies(ids []int) int {
	seen := make(map[int]bool)
	for _, id := range ids {
		seen[id] = true
	}
	return len(seen)
}

// count files in groups
func countGrouped(groups []Group) int {
	n := 0
	for _, group := range groups {
		n += len(group.IDs)
	}
	return n
}

// run parameter grid tests
func runGrid(outDir string, root string, files []File, dupMatrix [][]float64, minth float64, avgth float64, dup float64) error {
	scales := []float64{0.90, 1.00, 1.10}

	// calculate family, features and similarity matrix once
	family := makeFamilies(dupMatrix, dup)
	features := makeFeatures(files, family)
	matrix := makeMatrix(features)

	// experiment 1~3: keep minth, change avgth
	for i, scale := range scales {
		testMin := minth
		testAvg := clamp(avgth * scale)
		label := fmt.Sprintf("avgth %+.0f%%", (scale-1)*100)

		// run cluster
		groups, singles := cluster(matrix, testMin, testAvg)
		res := Result{
			Groups:   groups,
			Singles:  singles,
			Families: countFamilies(family),
		}

		// write result
		name := filepath.Join(outDir, fmt.Sprintf("test%d.txt", i+1))
		if err := writeTest(name, root, files, res, testMin, testAvg, dup, label); err != nil {
			return err
		}
		fmt.Printf("[%d/6] %s, minth=%.4f avgth=%.4f Group=%d GroupedFile=%d\n", i+1, label, testMin, testAvg, len(res.Groups), countGrouped(res.Groups))
	}

	// experiment 4~6: keep avgth, change minth
	for i, scale := range scales {
		testMin := clamp(minth * scale)
		testAvg := avgth
		label := fmt.Sprintf("minth %+.0f%%", (scale-1)*100)

		// run cluster
		groups, singles := cluster(matrix, testMin, testAvg)
		res := Result{
			Groups:   groups,
			Singles:  singles,
			Families: countFamilies(family),
		}

		// write result
		name := filepath.Join(outDir, fmt.Sprintf("test%d.txt", i+4))
		if err := writeTest(name, root, files, res, testMin, testAvg, dup, label); err != nil {
			return err
		}
		fmt.Printf("[%d/6] %s, minth=%.4f avgth=%.4f Group=%d GroupedFile=%d\n", i+4, label, testMin, testAvg, len(res.Groups), countGrouped(res.Groups))
	}

	fmt.Printf("Completed grid test (6): %s\n", outDir)
	return nil
}

// run CLI order
func run() error {
	fs := flag.NewFlagSet(os.Args[0], flag.ContinueOnError)
	fs.SetOutput(os.Stderr)
	fs.Usage = func() {
		fmt.Fprintln(os.Stderr, "namer [-minth F] [-avgth F] [-dup F] [-test] [-grid] targetdir")
	}

	minth := fs.Float64("minth", 0.18, "minimal similarity to group")
	avgth := fs.Float64("avgth", 0.22, "average similarity to group")
	dup := fs.Float64("dup", 0.70, "similarity to consider same content")
	test := fs.Bool("test", false, "run simulation only")
	grid := fs.Bool("grid", false, "test 6 pairs of minth/avgth")

	if err := fs.Parse(os.Args[1:]); err != nil {
		if err == flag.ErrHelp {
			return nil
		}
		return err
	}

	// check validity
	if fs.NArg() != 1 {
		fs.Usage()
		return fmt.Errorf("Need to specify 1 target dir")
	}
	if *minth <= 0 || *minth > 1 {
		return fmt.Errorf("-minth must be between 0 and 1")
	}
	if *avgth <= 0 || *avgth > 1 {
		return fmt.Errorf("-avgth must be between 0 and 1")
	}
	if *dup <= 0 || *dup > 1 {
		return fmt.Errorf("-dup must be between 0 and 1")
	}
	if !*test && *grid {
		*test = true
	}

	// load files to process
	root, err := filepath.Abs(fs.Arg(0))
	if err != nil {
		return err
	}
	files, err := loadDir(root)
	if err != nil {
		return err
	}
	if len(files) == 0 {
		return fmt.Errorf("No file to process: %s", root)
	} else {
		fmt.Printf("Loaded %d files to process\n", len(files))
	}

	// create duplicate similarity matrix
	dupFeatures := makeFeatures(files, nil)
	dupMatrix := makeMatrix(dupFeatures)
	dupFeatures = nil

	// run test
	if *test {
		if *grid {
			return runGrid("./", root, files, dupMatrix, *minth, *avgth, *dup)
		}

		// create families, features and similarity matrix
		family := makeFamilies(dupMatrix, *dup)
		features := makeFeatures(files, family)
		matrix := makeMatrix(features)

		// run clustering
		groups, singles := cluster(matrix, *minth, *avgth)
		res := Result{
			Groups:   groups,
			Singles:  singles,
			Families: countFamilies(family),
		}

		// write test result
		if err := writeTest("./test1.txt", root, files, res, *minth, *avgth, *dup, "Single Test"); err != nil {
			return err
		}
		fmt.Printf("Complete: Group=%d GroupedFile=%d Single=%d\n", len(res.Groups), countGrouped(res.Groups), len(res.Singles))
		return nil
	}

	// create families, features and similarity matrix
	family := makeFamilies(dupMatrix, *dup)
	features := makeFeatures(files, family)
	matrix := makeMatrix(features)

	// run clustering
	groups, singles := cluster(matrix, *minth, *avgth)
	res := Result{
		Groups:   groups,
		Singles:  singles,
		Families: countFamilies(family),
	}

	// organize files
	if err := organize(root, files, res.Groups); err != nil {
		return err
	}
	fmt.Printf("Complete: Group=%d GroupedFile=%d Single=%d\n", len(res.Groups), countGrouped(res.Groups), len(res.Singles))
	return nil
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "[ERROR] ", err)
	}
}
