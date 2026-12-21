"""Regression controls for compare_netlists.py. Run with python3 -I."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

COMPARATOR = Path(__file__).with_name("compare_netlists.py")


class CompareNetlistsTest(unittest.TestCase):
    def compare(self, old, new, expected, error=None):
        with tempfile.TemporaryDirectory() as directory:
            paths = [Path(directory, name) for name in ("old.v", "new.v")]
            for path, content in zip(paths, (old, new)):
                path.write_text(content, encoding="utf-8")
            run = subprocess.run([sys.executable, "-I", COMPARATOR, *paths],
                                 capture_output=True, text=True)
        self.assertEqual(run.returncode, expected, run.stdout + run.stderr)
        if error is None:
            self.assertIn("RESULT:", run.stdout)
        else:
            self.assertIn(error, run.stderr)
        return run.stdout

    def test_reversed_output_assignment(self):
        netlist = """module noc_tile(d, lk_out_valid);
  input d;
  output lk_out_valid;
  wire q_valid;
  sg13g2_inv_1 gate (
    .A(d),
    .Y(q_valid)
  );
  assign lk_out_valid = q_valid;
endmodule
"""
        self.compare(netlist, netlist.replace("q_valid", "renamed"), 0)
        self.compare(netlist, netlist.replace("lk_out_valid = q_valid",
                                              "q_valid = lk_out_valid"), 1)

    def test_tie_outputs(self):
        netlist = """module top(lo, hi);
  output lo;
  output hi;
  sg13g2_tielo a (
    .L_LO(lo)
  );
  sg13g2_tiehi b (
    .L_HI(hi)
  );
endmodule
"""
        counts = self.compare(netlist, netlist, 0)
        self.assertRegex(counts, r"(?m)^top\s+.*\s1 ->\s*1\s+1 ->\s*1\s+0 ->\s*0\s+0 ->\s*0\s+isomorphic$")
        self.compare(netlist, netlist.replace("sg13g2_tielo", "sg13g2_tiehi")
                                     .replace("L_LO(lo)", "L_HI(lo)"), 1)
        swapped = netlist.replace("L_LO(lo)", "L_LO(hi)").replace("L_HI(hi)", "L_HI(lo)")
        self.compare(netlist, swapped, 1)
        extra_pin = netlist.replace(".L_LO(lo)", ".L_LO(lo), .unexpected(hi)")
        self.compare(netlist, extra_pin, 1, error="expected one L_LO connection")

    def test_literal_input(self):
        netlist = """module top(y);
  output y;
  sg13g2_inv_1 gate (
    .A(1'h0),
    .Y(y)
  );
endmodule
"""
        self.compare(netlist, netlist.replace("1'h0", "1'b0"), 0)
        self.compare(netlist, netlist.replace("1'h0", "1'h1"), 1)

    def test_escaped_pin_input(self):
        netlist = r"""module top(\data(0) , \data(1) , y);
  input \data(0) ;
  input \data(1) ;
  output y;
  sg13g2_inv_1 gate (
    .A(\data(0) ),
    .Y(y)
  );
endmodule
"""
        self.compare(netlist, netlist.replace(".A(", r".\A ("), 0)
        self.compare(netlist, netlist.replace(r".A(\data(0) )", r".A(\data(1) )"), 1)

    def test_unsupported_pin_expression(self):
        netlist = """module top(a, y);
  input a;
  output y;
  sg13g2_inv_1 gate (
    .A(~(a)), .Y(y)
  );
endmodule
"""
        self.compare(netlist, netlist, 1, error="cannot read pin connection")

    def test_positional_interface(self):
        netlist = """module top(a, b,
 y);
  input a;
  input b;
  output y;
  sg13g2_inv_1 gate (
    .A(a),
    .Y(y)
  );
endmodule
"""
        self.compare(netlist, netlist.replace("  input a;\n  input b;", "  input b;\n  input a;"), 0)
        self.compare(netlist, netlist.replace("top(a, b,", "top(b, a,"), 1)

    def test_elaborated_counts(self):
        tile = """module tile(out);
  output out;
  sg13g2_tiehi tie (
    .L_HI(out)
  );
endmodule
"""
        first = """  tile a (
    .out(x)
  );
"""
        second = first.replace("tile a", "tile b").replace(".out(x)", ".out(y)")
        mesh = tile + "module mesh(x, y);\n  output x;\n  output y;\n" + first
        counts = self.compare(mesh + second + "endmodule\n", mesh + "endmodule\n", 1)
        # One textual standard cell in both files, instantiated twice vs once.
        self.assertRegex(counts, r"(?m)^all cells\s+1 ->\s*1\s+2 ->\s*1\s+\(-1\)$")


if __name__ == "__main__":
    unittest.main()
