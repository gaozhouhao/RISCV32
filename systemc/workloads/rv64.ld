ENTRY(_start)
PHDRS {
  code PT_LOAD FLAGS(5);
  data PT_LOAD FLAGS(6);
  tls PT_TLS FLAGS(4);
}
SECTIONS {
  . = 0x80000000;
  .text : { KEEP(*(.text.boot)) *(.text .text.*) } :code
  .rodata : { *(.srodata*) *(.rodata*) }
  .data : { *(.sdata*) *(.data*) } :data
  . = ALIGN(16);
  __tls_base = .;
  .tdata : { *(.tdata*) } :data :tls
  .tbss (NOLOAD) : { *(.tbss*) } :data :tls
  . = ADDR(.tbss) + SIZEOF(.tbss);
  .bss (NOLOAD) : { *(.sbss*) *(.bss*) *(COMMON) } :data
  __heap_start = ALIGN(16);
  __stack = 0x80000000 + __ram_bytes;
  __heap_end = __stack - 0x100000;
  ASSERT(__heap_start < __heap_end, "no space for heap and 1 MiB stack")
}
