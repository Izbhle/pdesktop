// SPDX-License-Identifier: GPL-3.0-or-later
import cpp

from File f
where exists(Function fn | fn.getFile() = f) and
      (f.getRelativePath().matches("src/%.cpp") or
       f.getRelativePath().matches("tests/%.cpp") or
       f.getRelativePath().matches("tools/%.cpp"))
select f.getRelativePath()
