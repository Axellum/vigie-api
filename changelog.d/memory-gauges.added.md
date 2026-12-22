- **Monitoring**: `/internal/metrics` tells the memory in use from the memory kept by the allocators: `vigie_api_python_live_blocks` (the
  blocks Python holds) and `vigie_api_malloc_bytes` (`used`, `free` and `mapped`, where the C library is glibc).
