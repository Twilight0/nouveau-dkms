GLSLANG ?= glslangValidator
CC ?= cc
CFLAGS ?= -O2 -Wall -Wextra
# The Mesa tree vendors the Vulkan headers; fall back to system ones if present.
VULKAN_INC ?= $(wildcard ../../build/mesa-26.3.1/include)
CFLAGS += $(if $(VULKAN_INC),-I$(VULKAN_INC))

all: vk-offscreen fullscreen.vert.spv fullscreen.frag.spv

vk-offscreen: main.c
	$(CC) $(CFLAGS) -o $@ $< -lvulkan

%.spv: %
	$(GLSLANG) -V $< -o $@

clean:
	rm -f vk-offscreen fullscreen.vert.spv fullscreen.frag.spv

.PHONY: all clean
