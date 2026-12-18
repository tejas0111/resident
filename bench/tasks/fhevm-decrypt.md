# Mission

In the repository at this commit, trace how a ciphertext handle becomes a decrypted
plaintext: from the contract that requests decryption to the callback that receives it.

1. Name every hop of the decryption lifecycle, in order, and cite it as `path:line`.
2. Name every function that can request a decryption, who is allowed to call it, and
   what access it grants over the requested handles.
3. Name every check on the returned plaintext or proof before it is accepted, and every
   place a result is accepted without a check.
4. Say what an attacker who can request decryptions can and cannot learn about another
   user's handle, and where that boundary is enforced.

# Evidence rules

- One citation per line: `path:line` or `path:start-end`.
- Next to each citation, give a verbatim quote from that file (at least 16 characters,
  in backticks). The quote must appear within 15 lines of the cited line.
- Do not put file names inside quotes; a line must contain exactly one path:line.
- Negative answers ("no other place") must name where you looked.
- Mark inferences as inferences. Say "not found" when you did not find something.
