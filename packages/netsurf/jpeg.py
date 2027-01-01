"""Build the IJG decompression API, using only the portable C implementation."""
import re


def decoder(b, tree):
    src = tree / "src"
    # The common header parser and master dispatch at run time to
    # precision-specific controllers, including the lossless paths.
    all_bits = "jdapistd jdcolor jddiffct jdlossls jdmainct jdpostct jdsample jutils"
    lossy = "jdcoefct jddctmgr jdmerge jidctflt jidctfst jidctint jidctred jquant1 jquant2"
    common = "jcomapi jdapimin jdatasrc jdhuff jdinput jdlhuff jdmarker jdmaster jdphuff jerror jmemmgr jmemnobs"
    values = {"JPEG_LIB_VERSION": "62", "VERSION": "3.1.0", "LIBJPEG_TURBO_VERSION_NUMBER": "3001000",
              "COPYRIGHT_YEAR": "1991-2024", "BUILD": "3.1.0", "HIDDEN": "", "INLINE": "inline",
              "THREAD_LOCAL": "_Thread_local", "CMAKE_PROJECT_NAME": "libjpeg-turbo", "SIZE_T": "__SIZEOF_SIZE_T__"}
    for header in ("jconfig.h", "jconfigint.h", "jversion.h"):
        text = (src / (header + ".in")).read_text()
        text = re.sub(r"@(\w+)@", lambda m: values[m[1]], text)
        text = re.sub(r"^#cmakedefine .*$", "", text, flags=re.M)
        (src / header).write_text(text)

    objects = []
    for bits, names in ((8, [common, all_bits, lossy]), (12, [all_bits, lossy]), (16, [all_bits])):
        for name in " ".join(names).split():
            obj = b.out / f"{name}-{bits}.o"
            flags = [*b.flags, f"-DBITS_IN_JSAMPLE={bits}", f"-I{src}"]
            b.run(["ok-cc", *flags, "-c", src / (name + ".c"), "-o", obj], b.out)
            objects.append(obj)
    b.library("libjpeg.a", objects)
