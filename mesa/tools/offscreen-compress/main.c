/*
 * vk-offscreen - minimal Vulkan throughput test for a dedicated color image.
 *
 * Unlike vkmark's swapchain (shared with the display), this target is a
 * dedicated, non-shared image, so NVK can select a compressed PTE kind when
 * the kernel advertises comp-capable UVMM pages.  Each frame blends a number
 * of full-screen triangles into the same color attachment; run it with and
 * without NVK_DEBUG=no_compression to compare.
 */
#include <vulkan/vulkan.h>

#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))

static void
die(const char *what, VkResult r)
{
    fprintf(stderr, "%s failed: VkResult %d\n", what, (int)r);
    exit(1);
}

static void
check(VkResult r, const char *what)
{
    if (r != VK_SUCCESS)
        die(what, r);
}

static double
now_sec(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

static uint32_t *
read_spirv(const char *path, size_t *words)
{
    FILE *f = fopen(path, "rb");
    long len;
    uint32_t *data;

    if (!f) {
        fprintf(stderr, "cannot open %s: %s\n", path, strerror(errno));
        exit(1);
    }
    if (fseek(f, 0, SEEK_END) || (len = ftell(f)) < 0 || (len % 4) != 0) {
        fprintf(stderr, "%s is not a SPIR-V word stream\n", path);
        exit(1);
    }
    rewind(f);
    data = malloc((size_t)len);
    if (!data || fread(data, 1, (size_t)len, f) != (size_t)len) {
        fprintf(stderr, "cannot read %s\n", path);
        exit(1);
    }
    fclose(f);
    *words = (size_t)len / 4;
    return data;
}

static uint32_t
find_memory_type(VkPhysicalDevice phys, uint32_t bits, VkMemoryPropertyFlags want)
{
    VkPhysicalDeviceMemoryProperties mp;
    uint32_t i;

    vkGetPhysicalDeviceMemoryProperties(phys, &mp);
    for (i = 0; i < mp.memoryTypeCount; i++) {
        if ((bits & (1u << i)) &&
            (mp.memoryTypes[i].propertyFlags & want) == want)
            return i;
    }
    return UINT32_MAX;
}

struct opts {
    uint32_t width;
    uint32_t height;
    uint32_t layers;
    double duration;
    bool no_blend;
};

static void
parse_opts(int argc, char **argv, struct opts *o)
{
    int i;

    o->width = 1920;
    o->height = 1080;
    o->layers = 16;
    o->duration = 3.0;

    for (i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--size") && i + 1 < argc) {
            if (sscanf(argv[++i], "%ux%u", &o->width, &o->height) != 2) {
                fprintf(stderr, "bad --size, expected WxH\n");
                exit(1);
            }
        } else if (!strcmp(argv[i], "--layers") && i + 1 < argc) {
            o->layers = (uint32_t)strtoul(argv[++i], NULL, 10);
        } else if (!strcmp(argv[i], "--duration") && i + 1 < argc) {
            o->duration = strtod(argv[++i], NULL);
        } else if (!strcmp(argv[i], "--no-blend")) {
            o->no_blend = true;
        } else {
            fprintf(stderr, "usage: %s [--size WxH] [--layers N] [--duration S] [--no-blend]\n",
                    argv[0]);
            exit(1);
        }
    }
}

int
main(int argc, char **argv)
{
    struct opts opt;
    VkApplicationInfo app = {
        .sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
        .pApplicationName = "vk-offscreen",
        .apiVersion = VK_API_VERSION_1_1,
    };
    VkInstanceCreateInfo ici = {
        .sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
        .pApplicationInfo = &app,
    };
    VkInstance instance;
    uint32_t phys_count = 0, phys_idx = 0, queue_family = 0;
    VkPhysicalDevice *phys;
    VkPhysicalDeviceProperties props;
    VkQueueFamilyProperties *qf;
    uint32_t qf_count = 0, i;
    float priority = 1.0f;
    VkDeviceQueueCreateInfo qci = {
        .sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
        .queueCount = 1,
        .pQueuePriorities = &priority,
    };
    VkDeviceCreateInfo dci = {
        .sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,
        .queueCreateInfoCount = 1,
        .pQueueCreateInfos = &qci,
    };
    VkDevice dev;
    VkQueue queue;
    VkFormat format = VK_FORMAT_R8G8B8A8_UNORM;
    VkFormatProperties fp;
    VkImageCreateInfo imgci = {
        .sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,
        .imageType = VK_IMAGE_TYPE_2D,
        .mipLevels = 1,
        .arrayLayers = 1,
        .samples = VK_SAMPLE_COUNT_1_BIT,
        .tiling = VK_IMAGE_TILING_OPTIMAL,
        .usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT |
                 VK_IMAGE_USAGE_TRANSFER_SRC_BIT,
        .sharingMode = VK_SHARING_MODE_EXCLUSIVE,
        .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED,
    };
    VkImage image;
    VkMemoryRequirements image_req;
    VkDeviceMemory image_mem;
    VkImageView view;
    VkAttachmentDescription att = {
        .format = VK_FORMAT_UNDEFINED,
        .samples = VK_SAMPLE_COUNT_1_BIT,
        .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR,
        .storeOp = VK_ATTACHMENT_STORE_OP_STORE,
        .stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE,
        .stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE,
        .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED,
        .finalLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
    };
    VkAttachmentReference att_ref = {
        .attachment = 0,
        .layout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
    };
    VkSubpassDescription subpass = {
        .pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS,
        .colorAttachmentCount = 1,
        .pColorAttachments = &att_ref,
    };
    VkSubpassDependency dep = {
        .srcSubpass = VK_SUBPASS_EXTERNAL,
        .dstSubpass = 0,
        .srcStageMask = VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT |
                        VK_PIPELINE_STAGE_TRANSFER_BIT,
        .dstStageMask = VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,
        .srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT,
        .dstAccessMask = VK_ACCESS_COLOR_ATTACHMENT_READ_BIT |
                         VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT,
    };
    VkRenderPassCreateInfo rpci = {
        .sType = VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO,
        .attachmentCount = 1,
        .pAttachments = &att,
        .subpassCount = 1,
        .pSubpasses = &subpass,
        .dependencyCount = 1,
        .pDependencies = &dep,
    };
    VkRenderPass rp;
    VkFramebufferCreateInfo fbci = {
        .sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO,
        .attachmentCount = 1,
        .pAttachments = &view,
        .layers = 1,
    };
    VkFramebuffer fb;
    size_t vert_words, frag_words;
    uint32_t *vert_code = read_spirv("fullscreen.vert.spv", &vert_words);
    uint32_t *frag_code = read_spirv("fullscreen.frag.spv", &frag_words);
    VkShaderModuleCreateInfo smci = {
        .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
    };
    VkPipelineShaderStageCreateInfo stages[2] = {
        {
            .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
            .stage = VK_SHADER_STAGE_VERTEX_BIT,
            .pName = "main",
        },
        {
            .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
            .stage = VK_SHADER_STAGE_FRAGMENT_BIT,
            .pName = "main",
        },
    };
    VkPipelineVertexInputStateCreateInfo vi = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO,
    };
    VkPipelineInputAssemblyStateCreateInfo ia = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
        .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST,
    };
    VkViewport vp = {
        .x = 0.0f,
        .y = 0.0f,
        .width = 0.0f,
        .height = 0.0f,
        .minDepth = 0.0f,
        .maxDepth = 1.0f,
    };
    VkRect2D sc = {
        .offset = { 0, 0 },
    };
    VkPipelineViewportStateCreateInfo vp_state = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO,
        .viewportCount = 1,
        .pViewports = &vp,
        .scissorCount = 1,
        .pScissors = &sc,
    };
    VkPipelineRasterizationStateCreateInfo rs = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,
        .polygonMode = VK_POLYGON_MODE_FILL,
        .cullMode = VK_CULL_MODE_NONE,
        .frontFace = VK_FRONT_FACE_COUNTER_CLOCKWISE,
        .lineWidth = 1.0f,
    };
    VkPipelineMultisampleStateCreateInfo ms = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,
        .rasterizationSamples = VK_SAMPLE_COUNT_1_BIT,
    };
    VkPipelineColorBlendAttachmentState cb_att = {
        .blendEnable = opt.no_blend ? VK_FALSE : VK_TRUE,
        .srcColorBlendFactor = VK_BLEND_FACTOR_SRC_ALPHA,
        .dstColorBlendFactor = VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,
        .colorBlendOp = VK_BLEND_OP_ADD,
        .srcAlphaBlendFactor = VK_BLEND_FACTOR_SRC_ALPHA,
        .dstAlphaBlendFactor = VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,
        .alphaBlendOp = VK_BLEND_OP_ADD,
        .colorWriteMask = VK_COLOR_COMPONENT_R_BIT |
                          VK_COLOR_COMPONENT_G_BIT |
                          VK_COLOR_COMPONENT_B_BIT |
                          VK_COLOR_COMPONENT_A_BIT,
    };
    VkPipelineColorBlendStateCreateInfo cb = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO,
        .attachmentCount = 1,
        .pAttachments = &cb_att,
    };
    VkPipelineLayoutCreateInfo plci = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
    };
    VkPipelineLayout layout;
    VkGraphicsPipelineCreateInfo gpci = {
        .sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO,
        .stageCount = 2,
        .pStages = stages,
        .pVertexInputState = &vi,
        .pInputAssemblyState = &ia,
        .pViewportState = &vp_state,
        .pRasterizationState = &rs,
        .pMultisampleState = &ms,
        .pColorBlendState = &cb,
        .layout = VK_NULL_HANDLE,
    };
    VkPipeline pipeline;
    VkCommandPoolCreateInfo cpci = {
        .sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
        .queueFamilyIndex = 0,
    };
    VkCommandPool pool;
    VkCommandBufferAllocateInfo cbai = {
        .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY,
        .commandBufferCount = 1,
    };
    VkCommandBuffer cmd;
    VkClearValue clear = {
        .color = { { 0.0f, 0.0f, 0.0f, 1.0f } },
    };
    VkRenderPassBeginInfo rpbi = {
        .sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,
        .renderArea = { { 0, 0 }, { 0, 0 } },
        .clearValueCount = 1,
        .pClearValues = &clear,
    };
    VkFenceCreateInfo fci = {
        .sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO,
    };
    VkFence fence;
    VkSubmitInfo si = {
        .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO,
        .commandBufferCount = 1,
        .pCommandBuffers = &cmd,
    };
    VkBufferCreateInfo bci = {
        .sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,
        .size = 0,
        .usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT,
        .sharingMode = VK_SHARING_MODE_EXCLUSIVE,
    };
    VkBuffer readback;
    VkMemoryRequirements rb_req;
    VkDeviceMemory rb_mem;
    VkBufferImageCopy region = {
        .imageSubresource = {
            .aspectMask = VK_IMAGE_ASPECT_COLOR_BIT,
            .layerCount = 1,
        },
        .imageExtent = { 0, 0, 1 },
    };
    VkCommandBuffer readback_cmd;
    VkCommandBufferAllocateInfo rcbai;
    void *mapped;
    uint8_t pixel[4] = { 0 };
    double t0, elapsed = 0.0;
    unsigned long frames = 0;

    parse_opts(argc, argv, &opt);

    check(vkCreateInstance(&ici, NULL, &instance), "vkCreateInstance");
    check(vkEnumeratePhysicalDevices(instance, &phys_count, NULL),
          "vkEnumeratePhysicalDevices");
    if (!phys_count) {
        fprintf(stderr, "no Vulkan physical devices\n");
        return 1;
    }
    phys = calloc(phys_count, sizeof(*phys));
    check(vkEnumeratePhysicalDevices(instance, &phys_count, phys),
          "vkEnumeratePhysicalDevices");

    for (i = 0; i < phys_count; i++) {
        vkGetPhysicalDeviceProperties(phys[i], &props);
        if (props.deviceType == VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU) {
            phys_idx = i;
            break;
        }
    }
    printf("device: %s (driver version 0x%08x)\n",
           props.deviceName, props.driverVersion);

    vkGetPhysicalDeviceQueueFamilyProperties(phys[phys_idx], &qf_count, NULL);
    qf = calloc(qf_count, sizeof(*qf));
    vkGetPhysicalDeviceQueueFamilyProperties(phys[phys_idx], &qf_count, qf);
    queue_family = UINT32_MAX;
    for (i = 0; i < qf_count; i++) {
        if (qf[i].queueFlags & VK_QUEUE_GRAPHICS_BIT) {
            queue_family = i;
            break;
        }
    }
    if (queue_family == UINT32_MAX) {
        fprintf(stderr, "no graphics queue\n");
        return 1;
    }
    qci.queueFamilyIndex = queue_family;
    check(vkCreateDevice(phys[phys_idx], &dci, NULL, &dev), "vkCreateDevice");
    vkGetDeviceQueue(dev, queue_family, 0, &queue);

    vkGetPhysicalDeviceFormatProperties(phys[phys_idx], format, &fp);
    if (!(fp.optimalTilingFeatures & VK_FORMAT_FEATURE_COLOR_ATTACHMENT_BIT)) {
        format = VK_FORMAT_B8G8R8A8_UNORM;
        vkGetPhysicalDeviceFormatProperties(phys[phys_idx], format, &fp);
        if (!(fp.optimalTilingFeatures & VK_FORMAT_FEATURE_COLOR_ATTACHMENT_BIT)) {
            fprintf(stderr, "no 32bpp color attachment format\n");
            return 1;
        }
    }
    printf("size: %ux%u format: %d layers: %u duration: %.1f s\n",
           opt.width, opt.height, (int)format, opt.layers, opt.duration);

    imgci.format = format;
    imgci.extent.width = opt.width;
    imgci.extent.height = opt.height;
    check(vkCreateImage(dev, &imgci, NULL, &image), "vkCreateImage");
    vkGetImageMemoryRequirements(dev, image, &image_req);
    {
        uint32_t mt = find_memory_type(phys[phys_idx], image_req.memoryTypeBits,
                                       VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
        if (mt == UINT32_MAX)
            mt = find_memory_type(phys[phys_idx], image_req.memoryTypeBits, 0);
        /* NVK only enables compression for a dedicated allocation: it
         * checks mem->dedicated_image == image at bind time.
         */
        VkMemoryDedicatedAllocateInfo dai = {
            .sType = VK_STRUCTURE_TYPE_MEMORY_DEDICATED_ALLOCATE_INFO,
            .image = image,
        };
        VkMemoryAllocateInfo mai = {
            .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
            .pNext = &dai,
            .allocationSize = image_req.size,
            .memoryTypeIndex = mt,
        };
        check(vkAllocateMemory(dev, &mai, NULL, &image_mem),
              "vkAllocateMemory(image)");
    }
    check(vkBindImageMemory(dev, image, image_mem, 0), "vkBindImageMemory");

    {
        VkImageViewCreateInfo vci = {
            .sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,
            .image = image,
            .viewType = VK_IMAGE_VIEW_TYPE_2D,
            .format = format,
            .subresourceRange = {
                .aspectMask = VK_IMAGE_ASPECT_COLOR_BIT,
                .levelCount = 1,
                .layerCount = 1,
            },
        };
        check(vkCreateImageView(dev, &vci, NULL, &view), "vkCreateImageView");
    }

    att.format = format;
    check(vkCreateRenderPass(dev, &rpci, NULL, &rp), "vkCreateRenderPass");
    fbci.renderPass = rp;
    fbci.width = opt.width;
    fbci.height = opt.height;
    check(vkCreateFramebuffer(dev, &fbci, NULL, &fb),
          "vkCreateFramebuffer");

    smci.codeSize = vert_words * 4;
    smci.pCode = vert_code;
    check(vkCreateShaderModule(dev, &smci, NULL, &stages[0].module),
          "vkCreateShaderModule(vert)");
    smci.codeSize = frag_words * 4;
    smci.pCode = frag_code;
    check(vkCreateShaderModule(dev, &smci, NULL, &stages[1].module),
          "vkCreateShaderModule(frag)");

    vp.width = (float)opt.width;
    vp.height = (float)opt.height;
    sc.extent.width = opt.width;
    sc.extent.height = opt.height;
    check(vkCreatePipelineLayout(dev, &plci, NULL, &layout),
          "vkCreatePipelineLayout");
    gpci.layout = layout;
    gpci.renderPass = rp;
    check(vkCreateGraphicsPipelines(dev, VK_NULL_HANDLE, 1, &gpci, NULL,
                                   &pipeline),
          "vkCreateGraphicsPipelines");

    cpci.queueFamilyIndex = queue_family;
    check(vkCreateCommandPool(dev, &cpci, NULL, &pool), "vkCreateCommandPool");
    cbai.commandPool = pool;
    check(vkAllocateCommandBuffers(dev, &cbai, &cmd),
          "vkAllocateCommandBuffers");

    {
        VkCommandBufferBeginInfo bi = {
            .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
        };
        check(vkBeginCommandBuffer(cmd, &bi), "vkBeginCommandBuffer");
        rpbi.renderPass = rp;
        rpbi.framebuffer = fb;
        rpbi.renderArea.extent.width = opt.width;
        rpbi.renderArea.extent.height = opt.height;
        vkCmdBeginRenderPass(cmd, &rpbi, VK_SUBPASS_CONTENTS_INLINE);
        vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, pipeline);
        for (i = 0; i < opt.layers; i++)
            vkCmdDraw(cmd, 3, 1, 0, 0);
        vkCmdEndRenderPass(cmd);
        check(vkEndCommandBuffer(cmd), "vkEndCommandBuffer");
    }

    check(vkCreateFence(dev, &fci, NULL, &fence), "vkCreateFence");
    t0 = now_sec();
    do {
        check(vkResetFences(dev, 1, &fence), "vkResetFences");
        check(vkQueueSubmit(queue, 1, &si, fence), "vkQueueSubmit");
        check(vkWaitForFences(dev, 1, &fence, VK_TRUE, UINT64_MAX),
              "vkWaitForFences");
        frames++;
        elapsed = now_sec() - t0;
    } while (elapsed < opt.duration);

    printf("frames: %lu  frame_time: %.3f ms  passes/s: %.1f\n",
           frames, elapsed * 1000.0 / (double)frames,
           (double)frames * (double)opt.layers / elapsed);

    bci.size = (VkDeviceSize)opt.width * opt.height * 4;
    check(vkCreateBuffer(dev, &bci, NULL, &readback), "vkCreateBuffer");
    vkGetBufferMemoryRequirements(dev, readback, &rb_req);
    {
        uint32_t mt = find_memory_type(phys[phys_idx], rb_req.memoryTypeBits,
                                       VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT |
                                       VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
        VkMemoryAllocateInfo mai = {
            .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
            .allocationSize = rb_req.size,
            .memoryTypeIndex = mt,
        };
        check(vkAllocateMemory(dev, &mai, NULL, &rb_mem),
              "vkAllocateMemory(readback)");
    }
    check(vkBindBufferMemory(dev, readback, rb_mem, 0), "vkBindBufferMemory");

    rcbai = cbai;
    check(vkAllocateCommandBuffers(dev, &rcbai, &readback_cmd),
          "vkAllocateCommandBuffers(readback)");
    {
        VkCommandBufferBeginInfo bi = {
            .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
        };
        check(vkBeginCommandBuffer(readback_cmd, &bi),
              "vkBeginCommandBuffer(readback)");
        region.imageExtent.width = opt.width;
        region.imageExtent.height = opt.height;
        vkCmdCopyImageToBuffer(readback_cmd, image,
                               VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
                               readback, 1, &region);
        check(vkEndCommandBuffer(readback_cmd), "vkEndCommandBuffer(readback)");
    }
    {
        VkSubmitInfo rsi = si;
        rsi.pCommandBuffers = &readback_cmd;
        check(vkQueueSubmit(queue, 1, &rsi, fence), "vkQueueSubmit(readback)");
        check(vkWaitForFences(dev, 1, &fence, VK_TRUE, UINT64_MAX),
              "vkWaitForFences(readback)");
    }
    check(vkMapMemory(dev, rb_mem, 0, 4, 0, &mapped), "vkMapMemory");
    memcpy(pixel, mapped, 4);
    vkUnmapMemory(dev, rb_mem);
    printf("pixel: %u,%u,%u,%u\n", pixel[0], pixel[1], pixel[2], pixel[3]);

    vkDeviceWaitIdle(dev);
    vkDestroyFence(dev, fence, NULL);
    vkDestroyBuffer(dev, readback, NULL);
    vkFreeMemory(dev, rb_mem, NULL);
    vkDestroyCommandPool(dev, pool, NULL);
    vkDestroyPipeline(dev, pipeline, NULL);
    vkDestroyPipelineLayout(dev, layout, NULL);
    vkDestroyShaderModule(dev, stages[0].module, NULL);
    vkDestroyShaderModule(dev, stages[1].module, NULL);
    vkDestroyFramebuffer(dev, fb, NULL);
    vkDestroyRenderPass(dev, rp, NULL);
    vkDestroyImageView(dev, view, NULL);
    vkDestroyImage(dev, image, NULL);
    vkFreeMemory(dev, image_mem, NULL);
    vkDestroyDevice(dev, NULL);
    vkDestroyInstance(instance, NULL);
    free(vert_code);
    free(frag_code);
    free(phys);
    free(qf);

    return 0;
}
