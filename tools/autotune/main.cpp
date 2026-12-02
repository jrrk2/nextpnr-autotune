// nextpnr-autotune: autotune.cpp as a program of its own. In synthgui the same file is `synthgui --tool autotune`.
#include "../common/toolio.hpp"

int autotune_main(int argc, char** argv);

int main(int argc, char** argv) {
    try {
        return autotune_main(argc, argv);
    } catch (const toolio::Exit& e) {
        return e.code;
    }
}
