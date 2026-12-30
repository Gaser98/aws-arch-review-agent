"""Tests for Terraform HCL2 parser and Mermaid diagram generator."""

from pathlib import Path

from arch_review.diagram import generate_mermaid_diagram
from arch_review.parser import load_terraform_dir, parse_terraform_files


def test_parse_and_diagram_insecure_web_app():
    stack_dir = Path(__file__).resolve().parent.parent / "eval/stacks/01-insecure-web-app"
    files = load_terraform_dir(stack_dir)
    stack = parse_terraform_files(files)

    assert not stack.parse_errors
    addrs = {r.address for r in stack.resources}
    assert "aws_vpc.main" in addrs
    assert "aws_security_group.web_sg" in addrs
    assert "aws_instance.web" in addrs

    diagram = generate_mermaid_diagram(stack)
    assert diagram.startswith("flowchart TB")
    assert "aws_instance_web" in diagram
    assert "-->" in diagram
