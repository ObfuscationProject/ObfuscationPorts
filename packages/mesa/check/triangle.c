#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <gbm.h>

#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static GLuint shader(GLenum type, const char *source)
{
    GLuint id = glCreateShader(type);
    GLint compiled = 0;
    glShaderSource(id, 1, &source, NULL);
    glCompileShader(id);
    glGetShaderiv(id, GL_COMPILE_STATUS, &compiled);
    if (!compiled) {
        glDeleteShader(id);
        return 0;
    }
    return id;
}

static bool triangle(void)
{
    static const GLfloat vertices[] = {-0.75f, -0.75f, 0.75f, -0.75f, 0.0f, 0.75f};
    GLuint vs = shader(GL_VERTEX_SHADER, "attribute vec2 pos; void main() { gl_Position = vec4(pos, 0., 1.); }");
    GLuint fs = shader(GL_FRAGMENT_SHADER, "void main() { gl_FragColor = vec4(1., 0., 0., 1.); }");
    if (!vs || !fs)
        return false;
    GLuint program = glCreateProgram();
    glAttachShader(program, vs);
    glAttachShader(program, fs);
    glBindAttribLocation(program, 0, "pos");
    glLinkProgram(program);
    GLint linked = 0;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    if (!linked)
        return false;

    /* GBM configs need not support EGL pbuffers. Use the same FBO on both platforms. */
    GLuint texture, fbo;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 64, 64, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glGenFramebuffers(1, &fbo);
    glBindFramebuffer(GL_FRAMEBUFFER, fbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0);
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE)
        return false;

    glViewport(0, 0, 64, 64);
    glClearColor(0, 0, 1, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    glUseProgram(program);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, vertices);
    glEnableVertexAttribArray(0);
    glDrawArrays(GL_TRIANGLES, 0, 3);

    GLubyte pixels[64][64][4];
    glReadPixels(0, 0, 64, 64, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
    if (glGetError() != GL_NO_ERROR)
        return false;
    /* Test every pixel except a narrow strip along the triangle edges. */
    for (int y = 0; y < 64; ++y) {
        for (int x = 0; x < 64; ++x) {
            int edge = 56 - y - abs(2 * x + 1 - 64);
            if (abs(edge) <= 2 || abs(y - 8) <= 1)
                continue;
            bool inside = y > 8 && edge > 0;
            const GLubyte *p = pixels[y][x];
            if (p[0] != (inside ? 255 : 0) || p[1] || p[2] != (inside ? 0 : 255) || p[3] != 255)
                return false;
        }
    }
    return true;
}

int main(void)
{
    EGLDisplay display = EGL_NO_DISPLAY;
    EGLContext context = EGL_NO_CONTEXT;
    struct gbm_device *gbm = NULL;
    char renderer[256] = "unavailable";
    const char *failure = "open renderD128";
    int fd = open("/dev/dri/renderD128", O_RDWR | O_CLOEXEC);
    if (fd >= 0) {
        failure = "gbm_create_device";
        gbm = gbm_create_device(fd);
        if (!gbm)
            goto done;
        display = eglGetPlatformDisplay(EGL_PLATFORM_GBM_KHR, gbm, NULL);
    } else {
        if (errno != ENOENT && errno != ENODEV && errno != ENXIO)
            goto done;
        failure = "select softpipe";
        if (setenv("LIBGL_ALWAYS_SOFTWARE", "1", 1) || setenv("GALLIUM_DRIVER", "softpipe", 1))
            goto done;
        display = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, EGL_DEFAULT_DISPLAY, NULL);
    }

    failure = "eglInitialize";
    if (display == EGL_NO_DISPLAY || !eglInitialize(display, NULL, NULL))
        goto done;
    const EGLint config_attrs[] = {
        EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_SURFACE_TYPE, 0, EGL_NONE
    };
    EGLConfig config;
    EGLint count;
    failure = "eglChooseConfig";
    if (!eglChooseConfig(display, config_attrs, &config, 1, &count) || count != 1)
        goto done;
    const EGLint ctx_attrs[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
    failure = "GLES 2 context";
    if (!eglBindAPI(EGL_OPENGL_ES_API))
        goto done;
    context = eglCreateContext(display, config, EGL_NO_CONTEXT, ctx_attrs);
    if (context == EGL_NO_CONTEXT || !eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, context))
        goto done;
    failure = "GL_RENDERER";
    const char *name = (const char *)glGetString(GL_RENDERER);
    if (!name || (fd < 0 && !strstr(name, "softpipe")))
        goto done;
    snprintf(renderer, sizeof(renderer), "%s", name);
    failure = triangle() ? NULL : "triangle readback";

done:
    if (context != EGL_NO_CONTEXT) {
        eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        eglDestroyContext(display, context);
    }
    if (display != EGL_NO_DISPLAY)
        eglTerminate(display);
    if (gbm)
        gbm_device_destroy(gbm);
    if (fd >= 0)
        close(fd);
    printf("GL_RENDERER=%s %s%s\n", renderer, failure ? "FAIL " : "PASS", failure ? failure : "");
    return failure != NULL;
}
