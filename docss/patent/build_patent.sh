#!/bin/bash

# Build script for patent_application.tex
# This script builds the patent application document

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Function to print colored messages
print_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Function to build patent document
build_patent() {
    print_info "Building patent application document with pdflatex (3 passes)..."
    
    print_info "Pass 1/3..."
    pdflatex -interaction=nonstopmode patent_application.tex > /dev/null 2>&1 || true
    
    print_info "Pass 2/3..."
    pdflatex -interaction=nonstopmode patent_application.tex > /dev/null 2>&1 || true
    
    print_info "Pass 3/3..."
    pdflatex -interaction=nonstopmode patent_application.tex
    
    print_success "Patent application PDF build completed!"
}

# Function to clean auxiliary files
clean() {
    print_info "Cleaning auxiliary files..."
    rm -f *.aux *.log *.out *.toc *.lof *.lot *.fdb_latexmk *.fls
    print_success "Cleaned auxiliary files!"
}

# Function to view PDF
view() {
    if [ -f "patent_application.pdf" ]; then
        print_info "Opening PDF..."
        xdg-open patent_application.pdf 2>/dev/null || open patent_application.pdf 2>/dev/null || start patent_application.pdf 2>/dev/null || print_error "Could not open PDF viewer"
    else
        print_error "PDF file not found! Build the document first."
        exit 1
    fi
}

# Main script logic
case "${1:-build}" in
    build)
        build_patent
        ;;
    clean)
        clean
        ;;
    view|open)
        view
        ;;
    *)
        print_info "Usage: ./build_patent.sh [build|clean|view]"
        ;;
esac
