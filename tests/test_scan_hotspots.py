"""Run: python3 -m unittest discover tests

A line that ends with "want: <rule> ..." must give exactly these rules. A line without the marker must give none.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "big-o-review", "scripts"))
from scan_hotspots import iter_files, scan_file  # noqa: E402

SAMPLES = {
"a.java": '''
class Demo {
    // for (int i = 0; i < n; i++) { repo.findById(i); }
    String label = "for (x : y) {";
    List<Item> load(List<Long> ids) throws IOException {
        for (Long id : ids) {
            out.add(itemRepository.findById(id).map(x -> x.name()).orElseThrow()); // want: db-call-in-loop
        }
        for (Item i : itemRepository.findAll()) use(i);
    }
    void braceless(List<Long> ids)
    {
        for (Long id : ids)
            itemRepository.findById(id); // want: db-call-in-loop
        itemRepository.flush();
    }
    int pairs(List<Integer> a, List<Integer> b) {
        for (int x : a) {
            for (int y : b) { // want: nested-loop
                if (x == y) c++;
            }
            if (b.contains(x)) c++; // want: linear-lookup-in-loop
            b.stream().filter(y -> y > x).findFirst(); // want: stream-in-loop
            line += x + ","; // want: string-concat-in-loop
            name = safe.matcher(x).replaceAll("");
            name = x.replaceAll("[a-z]+", ""); // want: regex-in-loop
        }
    }
    long fib(int n) {
        return n < 2 ? n : fib(n - 1) + fib(n - 2); // want: recursion
    }
    long fib(int n, Map<Integer, Long> memo) { return fib(n); }
    record Pair(int left, int right) {
        Pair(int both) { this(both, both); }
    }
    void clean(List<String> names) {
        Set<String> seen = new HashSet<>(names);
        for (String s : names) {
            if (seen.contains(s)) log(s);
        }
    }
}
''',
"b.cs": '''
class Demo {
    public async Task<int> Load(List<int> ids)
    {
        var known = new HashSet<int>(ids);
        foreach (var id in ids)
        {
            var o = await _context.Orders.FirstOrDefaultAsync(x => x.Id == id); // want: db-call-in-loop
            if (known.Contains(id)) n++;
            if (ids.Contains(id)) n++; // want: linear-lookup-in-loop
            await Send(id); // want: await-in-loop
        }
    }
}
''',
"c.ts": '''
export function join(users: User[], orders: Order[]) {
  const quote = /["'{]/;
  return orders.map((o) => {
    const u = users.find((x) => x.id === o.userId); // want: linear-lookup-in-loop
    return { ...o, user: u };
  });
}
const load = async (ids: number[]) => {
  for (const id of ids) {
    await prisma.user.findUnique({ where: { id } }); // want: db-call-in-loop
  }
  const seen = new Set(ids);
  while (queue.length) {
    queue.shift(); // want: remove-head-in-loop
  }
};
const total = (xs: number[]) => xs.reduce((acc, x) => acc + x, 0);
const byId = users.reduce((acc, u) => ({ ...acc, [u.id]: u }), {}); // want: copy-in-loop
''',
"d.go": '''
package main
func (s *Store) Load(ids []int) (map[string]interface{}, error) {
	for _, id := range ids {
		row := s.db.QueryRow("select 1 where id = $1", id) // want: db-call-in-loop
		if slices.Contains(ids, id) { // want: linear-lookup-in-loop
		}
	}
	return s.Load(ids[1:]) // want: recursion
}
''',
"e.rs": '''
impl Iterator for Demo {
    fn walk<'a>(&self, xs: &'a Vec<u32>) -> Option<u32> {
        for x in xs.iter() {
            if xs.contains(x) { hits += 1; } // want: linear-lookup-in-loop
            let r = Regex::new("a+").unwrap(); // want: regex-in-loop
        }
        self.name.map(|n| self.find(n))
    }
}
''',
"f.php": '''<p>Don't count { this</p>
<?php
function load($ids, $blocked) {
    foreach ($ids as $id) {
        $user = User::find($id); // want: db-call-in-loop
        if (in_array($id, $blocked)) { continue; } // want: linear-lookup-in-loop
        $all = array_merge($all, [$id]); # want: copy-in-loop
    }
}
''',
"g.rb": '''
class Demo
  def load(ids, blocked)
    ids.each do |id|
      user = User.find(id) # want: db-call-in-loop
      next if blocked.include?(id) # want: linear-lookup-in-loop
    end
    User.where(id: ids)
    lines.map { |line| { index: line.index } }
  end
end
''',
"h.py": '''
def load(ids, banned, kept: set):
    """See the note (it is long.

    for each id:
        ids.pop(0)
    """
    fixed, out = set(ids), []
    for i in user_repo.find_all():
        user_repo.find_one(i)  # want: db-call-in-loop
        if i in banned:  # want: linear-lookup-in-loop
            text += f"{i},"  # want: string-concat-in-loop
        if i in fixed or i in kept or i in ("a", "b"):
            total += 1
        while ids:  # want: nested-loop
            ids.pop(0)  # want: remove-head-in-loop
    return [x * 2 for x in ids]

def fact(n):
    return 1 if n < 2 else n * fact(n - 1)  # want: recursion

def orders(customers):
    return [c.order_set.count() for c in customers]  # want: db-call-in-loop

def grow(arr, parts):
    for p in parts:
        arr = np.append(arr, p)  # want: copy-in-loop
        box = np.concatenate([p.min(), p.max()])
    return arr, box

def rows(df):
    for i, row in df.iterrows():  # want: dataframe-row-loop
        print(row)
''',
}


class ScanTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = os.path.join(tmp.name, "test", "app")  # a parent folder named "test" must not hide the project
        os.makedirs(os.path.join(self.folder, "tests"))
        for name, body in {**SAMPLES, "tests/test_x.py": SAMPLES["h.py"]}.items():
            with open(os.path.join(self.folder, name), "w", encoding="utf-8") as fh:
                fh.write(body)

    def scan(self, name):
        return scan_file(os.path.join(self.folder, name))

    def test_rules_per_line(self):
        for name, body in SAMPLES.items():
            got = {}
            for f in self.scan(name):
                got.setdefault(f.line, set()).add(f.rule)
            for no, line in enumerate(body.splitlines(), 1):
                with self.subTest(file=name, line=no, code=line.strip()):
                    self.assertEqual(set(line.split("want:")[1].split()) if "want:" in line else set(), got.get(no, set()))

    def test_test_sources_are_skipped_only_below_the_given_folder(self):
        self.assertEqual(sorted(SAMPLES), [os.path.relpath(p, self.folder) for p in iter_files([self.folder], False)])
        self.assertIn(os.path.join("tests", "test_x.py"), [os.path.relpath(p, self.folder) for p in iter_files([self.folder], True)])

    def test_a_finding_names_its_function_and_loop(self):
        nested = next(f for f in self.scan("a.java") if f.rule == "nested-loop")
        self.assertEqual(("pairs", 18), (nested.method, nested.loop_line))
        fib = next(f for f in self.scan("a.java") if f.rule == "recursion")
        self.assertIn("Self-calls in the body: 2.", fib.message)

    def test_a_file_that_does_not_parse_is_reported(self):
        path = os.path.join(self.folder, "bad.py")
        with open(path, "w") as fh:
            fh.write("def f(:")
        self.assertIsNone(scan_file(path))


if __name__ == "__main__":
    unittest.main()
