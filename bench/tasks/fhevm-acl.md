# Mission

In the repository at this commit, trace how FHEVM decides who may use a ciphertext handle,
from the contract call that creates a handle to the check that rejects an unauthorized
user.

1. Name every hop of the access-control lifecycle, in order, and cite it as `path:line`.
2. Name every function that grants access (persistent, transient, or to this contract) and
   the state each one writes.
3. Name every path that consumes a handle without checking access, or that can widen
   access beyond the intended caller, and say whether it is a bug or a documented design
   choice.
4. Say what an attacker who controls one contract call can and cannot do to another
   user's handle, and where the boundary is enforced.

# Evidence rules

- One citation per line: `path:line` or `path:start-end`.
- Next to each citation, give a verbatim quote from that file (at least 16 characters,
  in backticks). The quote must appear within 15 lines of the cited line.
- Do not put file names inside quotes; a line must contain exactly one path:line.
- Negative answers ("no other place") must name where you looked.
- Mark inferences as inferences. Say "not found" when you did not find something.
